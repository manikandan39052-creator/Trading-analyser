"""Comprehensive TradeMind AI backend unit & integration tests."""

import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ai_agent.agent import detect_intent, extract_interval, extract_symbols
from database.db import init_db
from main import app
from market_providers.base import Candle, clean_candles, get_market_status, validate_candle
from ml_engine.features import build_feature_frame
from prediction_engine.engine import prediction_engine
from risk_engine.engine import analyze_risk, compute_position_sizing
from signal_engine.engine import detect_trend, generate_trading_signal
from technical_analysis.engine import analyze_technicals, candles_to_dataframe


def _make_synthetic_candles(n: int = 180, trend: float = 0.002, seed: int = 42) -> list[Candle]:
    """Deterministic OHLCV series strictly for unit-testing math formulas."""
    rng = np.random.default_rng(seed)
    price = 100.0
    base_ms = 1700000000000
    candles: list[Candle] = []
    for i in range(n):
        ret = trend + rng.normal(0, 0.01)
        o = price
        c = max(1.0, o * (1.0 + ret))
        h = max(o, c) * (1.0 + abs(rng.normal(0, 0.004)))
        l = min(o, c) * (1.0 - abs(rng.normal(0, 0.004)))
        v = float(1000 + abs(rng.normal(0, 250)))
        ms = base_ms + i * 3600 * 1000
        candles.append(
            Candle(
                timestamp=datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat(),
                open_time_ms=ms,
                open=round(o, 4),
                high=round(h, 4),
                low=round(l, 4),
                close=round(c, 4),
                volume=round(v, 2),
            )
        )
        price = c
    return candles


def test_candle_validation_rejects_corrupted_rows():
    good = Candle("2026-01-01T00:00:00+00:00", 1000, 100, 105, 98, 102, 500)
    bad_neg = Candle("2026-01-01T00:00:00+00:00", 2000, -1, 105, 98, 102, 500)
    bad_hl = Candle("2026-01-01T00:00:00+00:00", 3000, 100, 99, 102, 101, 500)
    bad_vol = Candle("2026-01-01T00:00:00+00:00", 4000, 100, 105, 98, 102, -5)
    assert validate_candle(good) is True
    assert validate_candle(bad_neg) is False
    assert validate_candle(bad_hl) is False
    assert validate_candle(bad_vol) is False
    cleaned = clean_candles([good, good, bad_neg, bad_hl, bad_vol])
    assert len(cleaned) == 1


def test_market_hours():
    sat_utc = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    assert get_market_status("CRYPTO", sat_utc)["status"] == "OPEN"
    assert get_market_status("INDIA", sat_utc)["status"] == "CLOSED"
    assert get_market_status("US", sat_utc)["status"] == "CLOSED"
    assert get_market_status("FOREX", sat_utc)["status"] == "CLOSED"


def test_technical_indicators_all_present_and_bounded():
    candles = _make_synthetic_candles(220, trend=0.0025)
    res = analyze_technicals(candles, "TEST", interval="1h")
    ind = res["indicators"]
    assert 0 <= ind["rsi_14"] <= 100
    assert ind["bb_upper"] > ind["bb_middle"] > ind["bb_lower"]
    assert ind["atr_14"] > 0
    assert ind["ema_9"] is not None
    assert ind["ema_20"] is not None
    assert ind["ema_50"] is not None
    assert ind["ema_200"] is not None
    assert ind["sma_20"] is not None
    assert ind["sma_50"] is not None
    assert ind["sma_200"] is not None
    assert ind["vwap"] is not None
    assert ind["obv"] is not None
    assert len(res["support_levels"]) >= 1
    assert len(res["resistance_levels"]) >= 1
    assert ind["volatility_annualized_pct"] > 0


def test_ml_features_have_no_future_leakage():
    candles = _make_synthetic_candles(150, trend=0.001)
    df1 = candles_to_dataframe(candles)
    df2 = df1.copy()
    # Mutate future tail aggressively
    df2.loc[120:, ["open", "high", "low", "close"]] *= 3.5
    f1 = build_feature_frame(df1, "1h").iloc[:120]
    f2 = build_feature_frame(df2, "1h").iloc[:120]
    pd.testing.assert_frame_equal(f1, f2, check_exact=False, rtol=1e-9, atol=1e-9)


def test_trend_and_signal_engine_calibration():
    up_candles = _make_synthetic_candles(220, trend=0.004, seed=7)
    ta_up = analyze_technicals(up_candles, "BULL", "1h")
    tr_up = detect_trend(ta_up)
    assert tr_up["trend"] in ("BULLISH", "STRONG BULLISH")
    assert len(tr_up["reasons"]) >= 3

    dn_candles = _make_synthetic_candles(220, trend=-0.004, seed=7)
    ta_dn = analyze_technicals(dn_candles, "BEAR", "1h")
    tr_dn = detect_trend(ta_dn)
    assert tr_dn["trend"] in ("BEARISH", "STRONG BEARISH")

    risk = analyze_risk(up_candles, "BULL", "1h")
    pred_stub = {"status": "model_not_ready", "models": {}, "ensemble": None}
    sig = generate_trading_signal("BULL", "1h", up_candles[-1].close, ta_up, tr_up, pred_stub, risk, "test", "delayed")
    assert sig["signal"] in ("BUY", "SELL", "HOLD", "NO SIGNAL")
    assert 25.0 <= sig["calibrated_confidence"] <= 82.0


def test_risk_and_position_sizing_math():
    candles = _make_synthetic_candles(120, trend=0.0005)
    risk = analyze_risk(candles, "RISKTEST", "1h", account_balance=10000, risk_pct=1.0)
    assert risk["max_drawdown_pct"] <= 0
    assert risk["expected_shortfall_95_pct"] <= 0
    assert risk["risk_level"] in ("LOW", "MEDIUM", "HIGH", "EXTREME")
    ps = compute_position_sizing(10000, 1.0, entry_price=100, stop_loss_price=95, target_price=110)
    assert math.isclose(ps["max_risk_amount"], 100.0)
    assert math.isclose(ps["recommended_units"], 20.0)
    assert math.isclose(ps["risk_reward_ratio"], 2.0)


def test_ml_trained_models_output_valid_probabilities():
    prediction_engine.reload()
    if not prediction_engine.is_ready():
        pytest.skip("Trained ML artifacts not present")
    candles = _make_synthetic_candles(160, trend=0.001, seed=99)
    out = prediction_engine.predict(candles, "BTCUSDT", "1h")
    assert out["status"] == "ready"
    assert set(out["models"].keys()) == {"xgboost", "lstm", "random_forest"}
    for m in out["models"].values():
        total = m["prob_up"] + m["prob_down"] + m["prob_sideways"]
        assert abs(total - 1.0) < 0.02
    assert abs(out["ensemble"]["prob_up"] + out["ensemble"]["prob_down"] + out["ensemble"]["prob_sideways"] - 1.0) < 0.02


def test_agent_intent_and_symbol_extraction():
    assert extract_symbols("Compare BTC and ETH on 4 hour chart") == ["BTCUSDT", "ETHUSDT"]
    assert extract_interval("Analyse ETH for the next hour") == "1h"
    assert extract_interval("Check NIFTY 50 daily trend") == "1d"
    assert extract_symbols("What is the current NIFTY 50 trend?") == ["NIFTY50"]
    assert detect_intent("Compare BTC and ETH", ["BTCUSDT", "ETHUSDT"]) == "compare"
    assert detect_intent("Which stocks are showing bullish momentum?", []) == "scan_bullish"
    assert detect_intent("Analyse Bitcoin right now", ["BTCUSDT"]) == "full_analysis"


def test_api_endpoints_auth_watchlist_alerts_ws():
    init_db()
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        st = client.get("/system/status")
        assert st.status_code == 200
        assert "providers" in st.json()

        assets = client.get("/market/assets?market=INDIA")
        assert assets.status_code == 200
        assert any(a["symbol"] == "NIFTY50" for a in assets.json()["assets"])

        # Position size endpoint
        ps = client.post(
            "/analysis/position-size",
            json={"account_balance": 20000, "risk_pct": 2.0, "entry_price": 500, "stop_loss_price": 480, "target_price": 540},
        )
        assert ps.status_code == 200
        assert ps.json()["recommended_units"] == 20.0

        # Auth register + login + watchlist CRUD
        email = f"test_{int(datetime.now(timezone.utc).timestamp() * 1000)}@trademind.test"
        reg = client.post("/auth/register", json={"email": email, "password": "StrongPassword123!", "full_name": "Quant Tester"})
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        me = client.get("/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["user"]["email"] == email

        add_wl = client.post("/watchlist", json={"symbol": "SOLUSDT"}, headers=headers)
        assert add_wl.status_code == 201

        del_wl = client.delete("/watchlist/SOLUSDT", headers=headers)
        assert del_wl.status_code == 200

        # Alert CRUD
        al = client.post("/alerts", json={"symbol": "BTCUSDT", "alert_type": "PRICE_ABOVE", "target_value": 999999}, headers=headers)
        assert al.status_code == 201
        aid = al.json()["id"]
        assert client.delete(f"/alerts/{aid}").status_code == 200

        # WebSocket check
        with client.websocket_connect("/ws/market") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "connected"
            ws.send_json({"action": "subscribe", "symbols": ["BTCUSDT"]})
            ack = ws.receive_json()
            assert ack["type"] == "subscribed"
