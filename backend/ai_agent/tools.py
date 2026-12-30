"""Verified backend tools invoked by the AI Trading Analyst agent.

Every single number returned to the LLM or user originates from these tools.
"""

from typing import Any, Optional

from market_providers.manager import market_manager
from prediction_engine.engine import prediction_engine
from risk_engine.engine import analyze_risk
from sentiment_engine.engine import fetch_market_news
from signal_engine.engine import detect_trend, generate_trading_signal
from technical_analysis.engine import analyze_technicals


async def get_market_price(symbol: str) -> dict[str, Any]:
    q = await market_manager.get_quote(symbol)
    return q.to_dict()


async def get_market_history(symbol: str, interval: str = "1h", limit: int = 120) -> dict[str, Any]:
    candles, provider, feed_type = await market_manager.get_history(symbol, interval=interval, limit=limit)
    return {
        "symbol": market_manager.normalize_symbol(symbol),
        "interval": interval,
        "provider": provider,
        "feed_type": feed_type,
        "count": len(candles),
        "latest": candles[-1].to_dict() if candles else None,
        "candles": [c.to_dict() for c in candles[-30:]],
    }


async def analyse_technical_indicators(symbol: str, interval: str = "1h") -> dict[str, Any]:
    norm = market_manager.normalize_symbol(symbol)
    candles, provider, feed_type = await market_manager.get_history(norm, interval=interval, limit=220)
    res = analyze_technicals(candles, norm, interval=interval, chart_points=60)
    res["provider"] = provider
    res["feed_type"] = feed_type
    res.pop("series", None)  # compact payload for LLM context
    return res


async def detect_market_trend(symbol: str, interval: str = "1h") -> dict[str, Any]:
    norm = market_manager.normalize_symbol(symbol)
    candles, provider, feed_type = await market_manager.get_history(norm, interval=interval, limit=220)
    ta = analyze_technicals(candles, norm, interval=interval, chart_points=30)
    htf_ta = None
    htf_map = {"1m": "15m", "5m": "1h", "15m": "4h", "30m": "4h", "1h": "1d", "4h": "1d", "1d": "1wk"}
    htf = htf_map.get(interval)
    if htf:
        try:
            htf_c, _, _ = await market_manager.get_history(norm, interval=htf, limit=120)
            if len(htf_c) >= 30:
                htf_ta = analyze_technicals(htf_c, norm, interval=htf, chart_points=20)
        except Exception:
            htf_ta = None
    trend = detect_trend(ta, htf_ta)
    trend["provider"] = provider
    trend["feed_type"] = feed_type
    return trend


async def predict_market_direction(symbol: str, interval: str = "1h") -> dict[str, Any]:
    norm = market_manager.normalize_symbol(symbol)
    candles, provider, feed_type = await market_manager.get_history(norm, interval=interval, limit=220)
    pred = prediction_engine.predict(candles, norm, interval=interval, persist=False)
    pred["provider"] = provider
    pred["feed_type"] = feed_type
    return pred


async def get_full_signal(symbol: str, interval: str = "1h") -> dict[str, Any]:
    norm = market_manager.normalize_symbol(symbol)
    candles, provider, feed_type = await market_manager.get_history(norm, interval=interval, limit=220)
    price = candles[-1].close
    try:
        q = await market_manager.get_quote(norm)
        price = q.price
        provider = q.provider
        feed_type = q.feed_type
    except Exception:
        pass
    ta = analyze_technicals(candles, norm, interval=interval, chart_points=20)
    trend = detect_trend(ta)
    pred = prediction_engine.predict(candles, norm, interval=interval, persist=False)
    risk = analyze_risk(candles, norm, interval=interval)
    return generate_trading_signal(norm, interval, price, ta, trend, pred, risk, provider, feed_type)


async def compare_assets(symbol_a: str, symbol_b: str, interval: str = "1h") -> dict[str, Any]:
    a = market_manager.normalize_symbol(symbol_a)
    b = market_manager.normalize_symbol(symbol_b)
    qa, qb = await get_market_price(a), await get_market_price(b)
    ta_a, ta_b = await analyse_technical_indicators(a, interval), await analyse_technical_indicators(b, interval)
    tr_a, tr_b = await detect_market_trend(a, interval), await detect_market_trend(b, interval)
    ra, rb = await analyse_market_risk(a, interval=interval), await analyse_market_risk(b, interval=interval)
    return {
        "interval": interval,
        "asset_a": {"quote": qa, "indicators": ta_a["indicators"], "trend": tr_a, "risk_level": ra["risk_level"], "volatility_pct": ra["historical_volatility_annualized_pct"]},
        "asset_b": {"quote": qb, "indicators": ta_b["indicators"], "trend": tr_b, "risk_level": rb["risk_level"], "volatility_pct": rb["historical_volatility_annualized_pct"]},
    }


async def run_scanner(
    mode: str = "bullish",
    market: Optional[str] = None,
    interval: str = "1h",
    min_rsi: Optional[float] = None,
    max_rsi: Optional[float] = None,
    min_vol_ratio: Optional[float] = None,
    limit: int = 12,
) -> dict[str, Any]:
    assets = market_manager.list_assets(market=market)[:16]
    rows: list[dict[str, Any]] = []
    for asset in assets:
        sym = asset["symbol"]
        try:
            candles, provider, feed_type = await market_manager.get_history(sym, interval=interval, limit=120)
            if len(candles) < 30:
                continue
            ta = analyze_technicals(candles, sym, interval=interval, chart_points=10)
            trend = detect_trend(ta)
            ind = ta["indicators"]
            rsi = ind.get("rsi_14")
            vol_r = ind.get("volume_ratio") or 1.0
            roc = ind.get("roc_10_pct") or 0.0
            vol_ann = ind.get("volatility_annualized_pct") or 0.0

            if min_rsi is not None and (rsi is None or rsi < min_rsi):
                continue
            if max_rsi is not None and (rsi is None or rsi > max_rsi):
                continue
            if min_vol_ratio is not None and vol_r < min_vol_ratio:
                continue

            item = {
                "symbol": sym,
                "display_name": asset["display_name"],
                "market": asset["market"],
                "exchange": asset["exchange"],
                "currency": asset["currency"],
                "price": ta["price"],
                "roc_10_pct": roc,
                "rsi_14": rsi,
                "rsi_state": ind.get("rsi_state"),
                "macd_crossover": ind.get("macd_crossover"),
                "volume_ratio": vol_r,
                "volatility_pct": vol_ann,
                "trend": trend["trend"],
                "trend_score": trend["trend_score"],
                "provider": provider,
                "feed_type": feed_type,
            }

            m = mode.lower()
            if m == "bullish" and trend["trend_score"] > 10:
                rows.append(item)
            elif m == "bearish" and trend["trend_score"] < -10:
                rows.append(item)
            elif m == "momentum":
                rows.append(item)
            elif m == "volume_breakout" and vol_r >= 1.2:
                rows.append(item)
            elif m == "rsi":
                if rsi is not None and (rsi <= 35 or rsi >= 65):
                    rows.append(item)
            elif m == "macd" and ind.get("macd_crossover") in ("Bullish Crossover", "Bearish Crossover", "Bullish Momentum"):
                rows.append(item)
            elif m == "volatility":
                rows.append(item)
            elif m in ("crypto", "forex"):
                if asset["market"] == m.upper():
                    rows.append(item)
            elif m == "all":
                rows.append(item)
        except Exception:
            continue

    m = mode.lower()
    if m == "bearish":
        rows.sort(key=lambda x: x["trend_score"])
    elif m == "momentum":
        rows.sort(key=lambda x: abs(x["roc_10_pct"]), reverse=True)
    elif m == "volume_breakout":
        rows.sort(key=lambda x: x["volume_ratio"], reverse=True)
    elif m == "volatility":
        rows.sort(key=lambda x: x["volatility_pct"], reverse=True)
    else:
        rows.sort(key=lambda x: x["trend_score"], reverse=True)

    return {"mode": mode, "market": market or "ALL", "interval": interval, "count": len(rows[:limit]), "results": rows[:limit]}


async def scan_bullish_assets(market: Optional[str] = None, interval: str = "1h") -> dict[str, Any]:
    return await run_scanner("bullish", market=market, interval=interval)


async def scan_bearish_assets(market: Optional[str] = None, interval: str = "1h") -> dict[str, Any]:
    return await run_scanner("bearish", market=market, interval=interval)


async def analyse_market_risk(
    symbol: str,
    interval: str = "1h",
    account_balance: float = 10000.0,
    risk_pct: float = 1.0,
) -> dict[str, Any]:
    norm = market_manager.normalize_symbol(symbol)
    candles, provider, feed_type = await market_manager.get_history(norm, interval=interval, limit=220)
    bench_sym = "BTCUSDT" if norm != "BTCUSDT" and norm.endswith("USDT") else ("SPX" if norm != "SPX" else None)
    bench_c = None
    if bench_sym:
        try:
            bench_c, _, _ = await market_manager.get_history(bench_sym, interval=interval, limit=220)
        except Exception:
            bench_c = None
    res = analyze_risk(
        candles,
        norm,
        interval=interval,
        account_balance=account_balance,
        risk_pct=risk_pct,
        benchmark_candles=bench_c,
        benchmark_symbol=bench_sym,
    )
    res["provider"] = provider
    res["feed_type"] = feed_type
    return res


async def get_market_news(symbol: Optional[str] = None, limit: int = 8) -> dict[str, Any]:
    items = await fetch_market_news(symbol=symbol, limit=limit)
    return {"symbol": symbol or "ALL", "count": len(items), "articles": items}
