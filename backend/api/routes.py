"""Complete REST API endpoints for TradeMind AI."""

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ai_agent.agent import run_analyst_turn
from ai_agent.tools import run_scanner
from authentication.auth import (
    create_access_token,
    get_current_user,
    get_current_user_optional,
    hash_password,
    verify_password,
)
from config import get_settings
from database.db import cache, get_db
from database.models import (
    AlertHistory,
    ChatMessage,
    ChatSession,
    ModelVersion,
    TradingSignal,
    User,
    Watchlist,
)
from market_providers.base import MarketDataUnavailableError
from market_providers.manager import market_manager
from ml_engine.trainer import train_all_models
from notification_engine.engine import evaluate_price_alerts, fcm_configured
from prediction_engine.engine import prediction_engine
from risk_engine.engine import analyze_risk, compute_position_sizing
from sentiment_engine.engine import fetch_market_news
from signal_engine.engine import detect_trend, generate_trading_signal
from technical_analysis.engine import analyze_technicals

router = APIRouter()


# ---------------------------------------------------------------------------
# Pydantic Request Schemas
# ---------------------------------------------------------------------------

class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field(default="Trader", min_length=1, max_length=120)


class LoginRequest(BaseModel):
    email: str
    password: str


class PreferencesUpdate(BaseModel):
    full_name: Optional[str] = None
    preferred_market: Optional[str] = None
    default_timeframe: Optional[str] = None
    theme_mode: Optional[str] = None
    refresh_interval_sec: Optional[int] = Field(default=None, ge=5, le=300)
    chat_style: Optional[str] = None
    notification_prefs: Optional[dict[str, bool]] = None
    fcm_token: Optional[str] = None


class WatchlistAddRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=32)
    notes: Optional[str] = Field(default=None, max_length=255)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: Optional[str] = None
    default_interval: str = "1h"


class PositionSizeRequest(BaseModel):
    account_balance: float = Field(..., gt=0)
    risk_pct: float = Field(..., gt=0, le=100)
    entry_price: float = Field(..., gt=0)
    stop_loss_price: float = Field(..., gt=0)
    target_price: Optional[float] = Field(default=None, gt=0)


class AlertCreateRequest(BaseModel):
    symbol: str
    alert_type: str  # PRICE_ABOVE | PRICE_BELOW | TREND_CHANGE | SIGNAL | VOLATILITY
    target_value: Optional[float] = None
    message: Optional[str] = None


class RetrainRequest(BaseModel):
    symbols: Optional[list[str]] = None
    interval: str = "1h"
    limit: int = Field(default=800, ge=200, le=1000)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _user_dto(u: User) -> dict[str, Any]:
    return {
        "id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "preferred_market": u.preferred_market,
        "default_timeframe": u.default_timeframe,
        "theme_mode": u.theme_mode,
        "refresh_interval_sec": u.refresh_interval_sec,
        "chat_style": u.chat_style,
        "notification_prefs": u.notification_prefs,
        "created_at": u.created_at.isoformat() if u.created_at else None,
    }


def _handle_data_error(exc: Exception) -> HTTPException:
    if isinstance(exc, MarketDataUnavailableError):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


# ---------------------------------------------------------------------------
# System / Health / Providers / Models
# ---------------------------------------------------------------------------

@router.get("/system/status")
def system_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    active_models = db.query(ModelVersion).filter(ModelVersion.is_active.is_(True)).all()
    return {
        "status": "online",
        "app": settings.app_name,
        "version": settings.app_version,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database": "postgresql" if settings.is_postgres else "sqlite",
        "cache": cache.status(),
        "llm_mode": settings.llm_provider if (settings.llm_provider != "none" and (settings.gemini_api_key or settings.openai_api_key)) else "grounded_tool_orchestrator",
        "fcm_configured": fcm_configured(),
        "ml_ready": prediction_engine.is_ready(),
        "active_models": [
            {
                "name": m.model_name,
                "version": m.version,
                "accuracy": m.accuracy,
                "macro_f1": m.macro_f1,
                "directional_hit_rate": m.directional_hit_rate,
                "samples": m.samples_count,
                "trained_at": m.trained_at.isoformat() if m.trained_at else None,
            }
            for m in active_models
        ],
        "market_hours": market_manager.market_hours_overview(),
        "providers": market_manager.provider_statuses(),
    }


@router.get("/system/providers")
def system_providers() -> dict[str, Any]:
    return {"providers": market_manager.provider_statuses(), "market_hours": market_manager.market_hours_overview()}


@router.get("/models/versions")
def list_model_versions(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.query(ModelVersion).order_by(ModelVersion.trained_at.desc()).limit(30).all()
    return {
        "ml_ready": prediction_engine.is_ready(),
        "manifest": prediction_engine.manifest(),
        "versions": [
            {
                "id": r.id,
                "model_name": r.model_name,
                "version": r.version,
                "symbols": r.trained_on_symbols,
                "interval": r.interval,
                "horizon_bars": r.horizon_bars,
                "samples_count": r.samples_count,
                "accuracy": r.accuracy,
                "macro_f1": r.macro_f1,
                "log_loss": r.log_loss,
                "directional_hit_rate": r.directional_hit_rate,
                "walk_forward_folds": r.walk_forward_folds,
                "metrics": r.metrics_json,
                "is_active": r.is_active,
                "trained_at": r.trained_at.isoformat() if r.trained_at else None,
            }
            for r in rows
        ],
    }


@router.post("/models/retrain")
async def trigger_retrain(req: RetrainRequest, background_tasks: BackgroundTasks) -> dict[str, Any]:
    async def _run():
        await train_all_models(symbols=req.symbols, interval=req.interval, limit=req.limit)
        prediction_engine.reload()

    background_tasks.add_task(lambda: asyncio.run(_run()))
    return {
        "status": "scheduled",
        "message": "Model retraining started in background using verified historical OHLCV data.",
        "symbols": req.symbols or ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"],
        "interval": req.interval,
    }


# ---------------------------------------------------------------------------
# Authentication & User Profile
# ---------------------------------------------------------------------------

@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(req: RegisterRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = req.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(email=email, full_name=req.full_name.strip(), password_hash=hash_password(req.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    # Seed sensible starter watchlist for new users
    for sym in ("BTCUSDT", "ETHUSDT", "NIFTY50", "AAPL"):
        db.add(Watchlist(user_id=user.id, symbol=sym))
    db.commit()
    token = create_access_token(user.id, user.email)
    return {"access_token": token, "token_type": "bearer", "user": _user_dto(user)}


@router.post("/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = req.email.strip().lower()
    user = db.query(User).filter(User.email == email, User.is_active.is_(True)).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    token = create_access_token(user.id, user.email)
    return {"access_token": token, "token_type": "bearer", "user": _user_dto(user)}


@router.get("/auth/me")
def get_me(user: User = Depends(get_current_user)) -> dict[str, Any]:
    return {"user": _user_dto(user)}


@router.put("/auth/preferences")
def update_preferences(
    req: PreferencesUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    for field in ("full_name", "preferred_market", "default_timeframe", "theme_mode", "refresh_interval_sec", "chat_style", "fcm_token"):
        val = getattr(req, field)
        if val is not None:
            setattr(user, field, val)
    if req.notification_prefs is not None:
        merged = dict(user.notification_prefs or {})
        merged.update(req.notification_prefs)
        user.notification_prefs = merged
    db.commit()
    db.refresh(user)
    return {"user": _user_dto(user)}


# ---------------------------------------------------------------------------
# Market Data Endpoints
# ---------------------------------------------------------------------------

@router.get("/market/assets")
def get_assets(
    market: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assets = market_manager.list_assets(market=market, query=q, db=db)
    return {"count": len(assets), "assets": assets}


@router.get("/market/overview")
async def market_overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    cached = cache.get("market_overview_v1")
    if cached:
        return cached

    all_symbols = [
        "NIFTY50", "BANKNIFTY", "SENSEX", "RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS",
        "SPX", "IXIC", "AAPL", "NVDA", "MSFT", "TSLA",
        "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
        "USDINR", "EURUSD", "GBPUSD", "USDJPY",
    ]
    quotes_map = await market_manager.get_quotes_batch(all_symbols, concurrency=10)
    quotes_list = [q.to_dict() for q in quotes_map.values()]

    by_market: dict[str, list[dict[str, Any]]] = {"INDIA": [], "US": [], "CRYPTO": [], "FOREX": []}
    for q in quotes_list:
        by_market.setdefault(q["market"], []).append(q)

    # Sentiment computed honestly from actual quotes' % moves
    advancing = sum(1 for q in quotes_list if q["change_pct"] > 0)
    declining = sum(1 for q in quotes_list if q["change_pct"] < 0)
    total = max(1, len(quotes_list))
    bull_pct = round(advancing / total * 100.0, 1)
    if bull_pct >= 62:
        sentiment_label = "BULLISH"
    elif bull_pct <= 38:
        sentiment_label = "BEARISH"
    else:
        sentiment_label = "MIXED / NEUTRAL"

    sorted_by_gain = sorted(quotes_list, key=lambda x: x["change_pct"], reverse=True)
    top_gainers = [q for q in sorted_by_gain if q["change_pct"] > 0][:5]
    top_losers = list(reversed([q for q in sorted_by_gain if q["change_pct"] < 0][-5:]))
    trending = sorted(quotes_list, key=lambda x: abs(x["change_pct"]), reverse=True)[:6]

    # Recently persisted AI signals from DB
    recent_signals_rows = db.query(TradingSignal).order_by(TradingSignal.generated_at.desc()).limit(6).all()
    recent_signals = [
        {
            "symbol": s.symbol,
            "interval": s.interval,
            "signal": s.signal_type,
            "trend": s.trend,
            "price": s.price,
            "calibrated_confidence": s.calibrated_confidence,
            "risk_level": s.risk_level,
            "feed_type": s.feed_type,
            "generated_at": s.generated_at.isoformat() if s.generated_at else None,
        }
        for s in recent_signals_rows
    ]

    result = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "connection_status": "connected" if quotes_list else "disconnected",
        "verified_assets_count": len(quotes_list),
        "requested_assets_count": len(all_symbols),
        "overall_sentiment": {
            "label": sentiment_label,
            "bullish_pct": bull_pct,
            "bearish_pct": round(100.0 - bull_pct, 1),
            "advancing": advancing,
            "declining": declining,
            "unchanged": max(0, len(quotes_list) - advancing - declining),
        },
        "market_hours": market_manager.market_hours_overview(),
        "markets": by_market,
        "trending": trending,
        "top_gainers": top_gainers,
        "top_losers": top_losers,
        "recent_signals": recent_signals,
        "feed_notice": "Crypto prices are real-time from Binance Public Vision. Equities/Indices/FX use delayed public feeds unless broker API keys are configured.",
    }
    cache.set("market_overview_v1", result, ttl_seconds=25)
    return result


@router.get("/market/price/{symbol}")
async def get_price(symbol: str, refresh: bool = Query(default=False)) -> dict[str, Any]:
    try:
        q = await market_manager.get_quote(symbol, force_refresh=refresh)
        await evaluate_price_alerts(q.symbol, q.price)
        return q.to_dict()
    except Exception as exc:
        raise _handle_data_error(exc)


@router.get("/market/history/{symbol}")
async def get_history(
    symbol: str,
    interval: str = Query(default="1h"),
    limit: int = Query(default=200, ge=20, le=500),
) -> dict[str, Any]:
    try:
        asset = market_manager.get_asset(symbol)
        if not asset:
            raise HTTPException(status_code=404, detail=f"Unknown symbol: {symbol}")
        candles, provider, feed_type = await market_manager.get_history(symbol, interval=interval, limit=limit)
        return {
            "symbol": asset["symbol"],
            "display_name": asset["display_name"],
            "interval": interval,
            "supported_intervals": market_manager.supported_intervals_for(asset),
            "provider": provider,
            "feed_type": feed_type,
            "count": len(candles),
            "candles": [c.to_dict() for c in candles],
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise _handle_data_error(exc)


# ---------------------------------------------------------------------------
# Technical, Trend, ML Prediction, Signal & Risk Analysis Endpoints
# ---------------------------------------------------------------------------

@router.get("/analysis/technical/{symbol}")
async def analysis_technical(symbol: str, interval: str = Query(default="1h")) -> dict[str, Any]:
    try:
        norm = market_manager.normalize_symbol(symbol)
        candles, provider, feed_type = await market_manager.get_history(norm, interval=interval, limit=240)
        res = analyze_technicals(candles, norm, interval=interval, chart_points=120)
        res["provider"] = provider
        res["feed_type"] = feed_type
        return res
    except Exception as exc:
        raise _handle_data_error(exc)


@router.get("/analysis/trend/{symbol}")
async def analysis_trend(symbol: str, interval: str = Query(default="1h")) -> dict[str, Any]:
    try:
        norm = market_manager.normalize_symbol(symbol)
        candles, provider, feed_type = await market_manager.get_history(norm, interval=interval, limit=240)
        ta = analyze_technicals(candles, norm, interval=interval, chart_points=40)
        htf_map = {"1m": "15m", "5m": "1h", "15m": "4h", "30m": "4h", "1h": "1d", "4h": "1d", "1d": "1wk"}
        htf_ta = None
        htf = htf_map.get(interval)
        if htf:
            try:
                hc, _, _ = await market_manager.get_history(norm, interval=htf, limit=120)
                if len(hc) >= 30:
                    htf_ta = analyze_technicals(hc, norm, interval=htf, chart_points=20)
            except Exception:
                htf_ta = None
        res = detect_trend(ta, htf_ta)
        res["provider"] = provider
        res["feed_type"] = feed_type
        return res
    except Exception as exc:
        raise _handle_data_error(exc)


@router.get("/analysis/predict/{symbol}")
async def analysis_predict(symbol: str, interval: str = Query(default="1h")) -> dict[str, Any]:
    try:
        norm = market_manager.normalize_symbol(symbol)
        candles, provider, feed_type = await market_manager.get_history(norm, interval=interval, limit=240)
        pred = prediction_engine.predict(candles, norm, interval=interval, persist=True)
        pred["provider"] = provider
        pred["feed_type"] = feed_type
        return pred
    except Exception as exc:
        raise _handle_data_error(exc)


@router.get("/analysis/signal/{symbol}")
async def analysis_signal(
    symbol: str,
    interval: str = Query(default="1h"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        norm = market_manager.normalize_symbol(symbol)
        candles, provider, feed_type = await market_manager.get_history(norm, interval=interval, limit=240)
        price = candles[-1].close
        try:
            q = await market_manager.get_quote(norm)
            price = q.price
            provider = q.provider
            feed_type = q.feed_type
        except Exception:
            pass
        ta = analyze_technicals(candles, norm, interval=interval, chart_points=30)
        trend = detect_trend(ta)
        pred = prediction_engine.predict(candles, norm, interval=interval, persist=False)
        risk = analyze_risk(candles, norm, interval=interval)
        sig = generate_trading_signal(norm, interval, price, ta, trend, pred, risk, provider, feed_type)

        # Persist signal to database for Home feed & audit trail
        probs = sig.get("model_probabilities") or {}
        db.add(
            TradingSignal(
                symbol=norm,
                interval=interval,
                signal_type=sig["signal"],
                trend=sig["trend"],
                price=sig["price"],
                calibrated_confidence=sig["calibrated_confidence"],
                risk_level=sig["risk_level"],
                prob_up=probs.get("prob_up"),
                prob_down=probs.get("prob_down"),
                prob_sideways=probs.get("prob_sideways"),
                supporting_indicators=sig["supporting_indicators"],
                invalidation_condition=sig["invalidation_condition"],
                explanation=sig["explanation"],
                data_provider=provider,
                feed_type=feed_type,
                expires_at=datetime.fromisoformat(sig["expires_at"]) if sig.get("expires_at") else None,
            )
        )
        db.commit()
        return sig
    except Exception as exc:
        raise _handle_data_error(exc)


@router.get("/analysis/risk/{symbol}")
async def analysis_risk(
    symbol: str,
    interval: str = Query(default="1h"),
    balance: float = Query(default=10000.0, gt=0),
    risk_pct: float = Query(default=1.0, gt=0, le=20),
) -> dict[str, Any]:
    try:
        norm = market_manager.normalize_symbol(symbol)
        candles, provider, feed_type = await market_manager.get_history(norm, interval=interval, limit=240)
        bench_sym = "BTCUSDT" if norm.endswith("USDT") and norm != "BTCUSDT" else ("SPX" if norm != "SPX" else None)
        bench_c = None
        if bench_sym:
            try:
                bench_c, _, _ = await market_manager.get_history(bench_sym, interval=interval, limit=240)
            except Exception:
                bench_c = None
        res = analyze_risk(candles, norm, interval=interval, account_balance=balance, risk_pct=risk_pct, benchmark_candles=bench_c, benchmark_symbol=bench_sym)
        res["provider"] = provider
        res["feed_type"] = feed_type
        return res
    except Exception as exc:
        raise _handle_data_error(exc)


@router.post("/analysis/position-size")
def position_size_calc(req: PositionSizeRequest) -> dict[str, Any]:
    try:
        return compute_position_sizing(
            account_balance=req.account_balance,
            risk_pct=req.risk_pct,
            entry_price=req.entry_price,
            stop_loss_price=req.stop_loss_price,
            target_price=req.target_price,
        )
    except Exception as exc:
        raise _handle_data_error(exc)


# ---------------------------------------------------------------------------
# Market Scanner Endpoints
# ---------------------------------------------------------------------------

@router.get("/scanner/bullish")
async def scanner_bullish(market: Optional[str] = Query(default=None), interval: str = Query(default="1h")) -> dict[str, Any]:
    return await run_scanner("bullish", market=market, interval=interval)


@router.get("/scanner/bearish")
async def scanner_bearish(market: Optional[str] = Query(default=None), interval: str = Query(default="1h")) -> dict[str, Any]:
    return await run_scanner("bearish", market=market, interval=interval)


@router.get("/scanner/scan")
async def scanner_generic(
    mode: str = Query(default="bullish"),
    market: Optional[str] = Query(default=None),
    interval: str = Query(default="1h"),
    min_rsi: Optional[float] = Query(default=None),
    max_rsi: Optional[float] = Query(default=None),
    min_vol_ratio: Optional[float] = Query(default=None),
) -> dict[str, Any]:
    return await run_scanner(
        mode=mode,
        market=market if market and market.upper() != "ALL" else None,
        interval=interval,
        min_rsi=min_rsi,
        max_rsi=max_rsi,
        min_vol_ratio=min_vol_ratio,
    )


# ---------------------------------------------------------------------------
# Financial News Sentiment
# ---------------------------------------------------------------------------

@router.get("/news")
async def get_news(limit: int = Query(default=15, ge=1, le=30)) -> dict[str, Any]:
    articles = await fetch_market_news(symbol=None, limit=limit)
    return {"count": len(articles), "articles": articles}


@router.get("/news/{symbol}")
async def get_news_for_symbol(symbol: str, limit: int = Query(default=10, ge=1, le=20)) -> dict[str, Any]:
    norm = market_manager.normalize_symbol(symbol)
    articles = await fetch_market_news(symbol=norm, limit=limit)
    return {"symbol": norm, "count": len(articles), "articles": articles}


# ---------------------------------------------------------------------------
# AI Analyst Conversational Endpoints
# ---------------------------------------------------------------------------

@router.post("/chat")
async def chat_with_analyst(
    req: ChatRequest,
    user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sid = req.session_id or str(uuid.uuid4())
    session = db.query(ChatSession).filter(ChatSession.id == sid).first()
    if not session:
        title = req.message.strip()[:60]
        session = ChatSession(id=sid, user_id=user.id if user else None, title=title)
        db.add(session)
        db.commit()

    # Load recent conversation history for memory
    past_msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == sid)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in past_msgs[-8:]]

    # Persist user message
    db.add(ChatMessage(session_id=sid, role="user", content=req.message))
    session.updated_at = datetime.now(timezone.utc)
    db.commit()

    # Run grounded AI analyst tool orchestrator
    result = await run_analyst_turn(
        user_message=req.message,
        history=history,
        default_interval=req.default_interval,
    )

    assistant_msg = ChatMessage(
        session_id=sid,
        role="assistant",
        content=result["reply"],
        tools_used=result["tools_used"],
        data_freshness=result["data_freshness"],
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(assistant_msg)

    return {
        "session_id": sid,
        "message_id": assistant_msg.id,
        "reply": result["reply"],
        "intent": result["intent"],
        "tools_used": result["tools_used"],
        "data_freshness": result["data_freshness"],
        "llm_mode": result["llm_mode"],
        "created_at": assistant_msg.created_at.isoformat() if assistant_msg.created_at else datetime.now(timezone.utc).isoformat(),
    }


@router.get("/chat/sessions")
def list_chat_sessions(
    user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(ChatSession)
    if user:
        q = q.filter((ChatSession.user_id == user.id) | (ChatSession.user_id.is_(None)))
    sessions = q.order_by(ChatSession.updated_at.desc()).limit(30).all()
    return {
        "sessions": [
            {
                "id": s.id,
                "title": s.title,
                "created_at": s.created_at.isoformat() if s.created_at else None,
                "updated_at": s.updated_at.isoformat() if s.updated_at else None,
            }
            for s in sessions
        ]
    }


@router.get("/chat/sessions/{session_id}")
def get_chat_session(session_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    s = db.query(ChatSession).filter(ChatSession.id == session_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Chat session not found")
    msgs = db.query(ChatMessage).filter(ChatMessage.session_id == session_id).order_by(ChatMessage.created_at.asc()).all()
    return {
        "id": s.id,
        "title": s.title,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "tools_used": m.tools_used,
                "data_freshness": m.data_freshness,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in msgs
        ],
    }


@router.delete("/chat/sessions/{session_id}")
def delete_chat_session(session_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    s = db.query(ChatSession).filter(ChatSession.id == session_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Chat session not found")
    db.delete(s)
    db.commit()
    return {"deleted": True, "session_id": session_id}


# ---------------------------------------------------------------------------
# Watchlist Endpoints (DB-synced across sessions)
# ---------------------------------------------------------------------------

def _resolve_watchlist_user(user: Optional[User], db: Session) -> Optional[User]:
    return user


@router.get("/watchlist")
async def get_watchlist(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = db.query(Watchlist).filter(Watchlist.user_id == user.id).order_by(Watchlist.added_at.desc()).all()
    symbols = [r.symbol for r in rows]
    quotes = await market_manager.get_quotes_batch(symbols) if symbols else {}

    items = []
    for r in rows:
        asset = market_manager.get_asset(r.symbol, db=db) or {"symbol": r.symbol, "display_name": r.symbol, "market": "UNKNOWN", "exchange": "", "currency": "USD"}
        q = quotes.get(r.symbol)
        # Lightweight cached latest signal from DB
        sig_row = (
            db.query(TradingSignal)
            .filter(TradingSignal.symbol == r.symbol)
            .order_by(TradingSignal.generated_at.desc())
            .first()
        )
        items.append(
            {
                "symbol": r.symbol,
                "display_name": asset["display_name"],
                "market": asset["market"],
                "exchange": asset["exchange"],
                "currency": q.currency if q else asset["currency"],
                "notes": r.notes,
                "added_at": r.added_at.isoformat() if r.added_at else None,
                "quote": q.to_dict() if q else None,
                "latest_trend": sig_row.trend if sig_row else None,
                "latest_signal": sig_row.signal_type if sig_row else None,
            }
        )
    return {"count": len(items), "items": items}


@router.post("/watchlist", status_code=status.HTTP_201_CREATED)
def add_watchlist_item(
    req: WatchlistAddRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    norm = market_manager.normalize_symbol(req.symbol)
    asset = market_manager.get_asset(norm, db=db)
    if not asset:
        raise HTTPException(status_code=404, detail=f"Asset '{req.symbol}' is not in the supported catalog.")
    exists = db.query(Watchlist).filter(Watchlist.user_id == user.id, Watchlist.symbol == norm).first()
    if exists:
        return {"symbol": norm, "status": "already_exists"}
    db.add(Watchlist(user_id=user.id, symbol=norm, notes=req.notes))
    db.commit()
    return {"symbol": norm, "status": "added"}


@router.delete("/watchlist/{symbol}")
def remove_watchlist_item(
    symbol: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    norm = market_manager.normalize_symbol(symbol)
    row = db.query(Watchlist).filter(Watchlist.user_id == user.id, Watchlist.symbol == norm).first()
    if not row:
        raise HTTPException(status_code=404, detail=f"{norm} is not in your watchlist.")
    db.delete(row)
    db.commit()
    return {"symbol": norm, "status": "removed"}


# ---------------------------------------------------------------------------
# Alerts & Notification History
# ---------------------------------------------------------------------------

@router.get("/alerts")
def list_alerts(
    user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(AlertHistory)
    if user:
        q = q.filter((AlertHistory.user_id == user.id) | (AlertHistory.user_id.is_(None)))
    rows = q.order_by(AlertHistory.created_at.desc()).limit(50).all()
    return {
        "alerts": [
            {
                "id": r.id,
                "symbol": r.symbol,
                "alert_type": r.alert_type,
                "target_value": r.target_value,
                "message": r.message,
                "is_triggered": r.is_triggered,
                "is_read": r.is_read,
                "is_active": r.is_active,
                "triggered_at": r.triggered_at.isoformat() if r.triggered_at else None,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.post("/alerts", status_code=status.HTTP_201_CREATED)
def create_alert(
    req: AlertCreateRequest,
    user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    norm = market_manager.normalize_symbol(req.symbol)
    msg = req.message or f"Alert for {norm}: {req.alert_type} {req.target_value or ''}".strip()
    row = AlertHistory(
        user_id=user.id if user else None,
        symbol=norm,
        alert_type=req.alert_type.upper(),
        target_value=req.target_value,
        message=msg,
        is_active=True,
        is_triggered=False,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "symbol": row.symbol, "alert_type": row.alert_type, "target_value": row.target_value, "message": row.message}


@router.delete("/alerts/{alert_id}")
def delete_alert(alert_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = db.query(AlertHistory).filter(AlertHistory.id == alert_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Alert not found")
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": alert_id}
