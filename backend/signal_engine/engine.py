"""Multi-factor AI Market Trend Detection and Calibrated Trading Signal Engine."""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional


def detect_trend(
    ta_result: dict[str, Any],
    htf_ta_result: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Classify market trend across 5 regimes using multi-factor reasoning.

    Regimes: STRONG BULLISH | BULLISH | SIDEWAYS | BEARISH | STRONG BEARISH
    """
    ind = ta_result["indicators"]
    price = float(ta_result["price"])
    score = 0.0
    max_score = 0.0
    reasons: list[dict[str, str]] = []

    # 1. Moving average alignment (weight 2.5)
    ema9, ema20, ema50, ema200 = ind.get("ema_9"), ind.get("ema_20"), ind.get("ema_50"), ind.get("ema_200")
    if ema9 and ema20 and ema50:
        max_score += 2.5
        if price > ema9 > ema20 > ema50:
            score += 2.5
            reasons.append({"factor": "EMA Alignment", "bias": "BULLISH", "detail": f"Price ({price:.2f}) stacked above EMA 9 > 20 > 50."})
        elif price < ema9 < ema20 < ema50:
            score -= 2.5
            reasons.append({"factor": "EMA Alignment", "bias": "BEARISH", "detail": f"Price ({price:.2f}) stacked below EMA 9 < 20 < 50."})
        elif ema9 > ema20 and price > ema50:
            score += 1.25
            reasons.append({"factor": "EMA Alignment", "bias": "BULLISH", "detail": "EMA 9 > EMA 20 with price holding above EMA 50."})
        elif ema9 < ema20 and price < ema50:
            score -= 1.25
            reasons.append({"factor": "EMA Alignment", "bias": "BEARISH", "detail": "EMA 9 < EMA 20 with price below EMA 50."})
        else:
            reasons.append({"factor": "EMA Alignment", "bias": "NEUTRAL", "detail": "Moving averages are tangled / transitioning."})

    if ema200:
        max_score += 1.0
        if price > ema200:
            score += 1.0
            reasons.append({"factor": "Long-Term EMA 200", "bias": "BULLISH", "detail": f"Trading above EMA 200 ({ema200:.2f})."})
        else:
            score -= 1.0
            reasons.append({"factor": "Long-Term EMA 200", "bias": "BEARISH", "detail": f"Trading below EMA 200 ({ema200:.2f})."})

    # 2. RSI momentum regime (weight 1.5)
    rsi = ind.get("rsi_14")
    if rsi is not None:
        max_score += 1.5
        if 55 <= rsi < 75:
            score += 1.5
            reasons.append({"factor": "RSI (14)", "bias": "BULLISH", "detail": f"RSI at {rsi:.1f} reflects constructive upward momentum."})
        elif rsi >= 75:
            score += 0.6
            reasons.append({"factor": "RSI (14)", "bias": "CAUTION", "detail": f"RSI at {rsi:.1f} is stretched/overbought; pullback risk elevated."})
        elif 25 < rsi <= 45:
            score -= 1.5
            reasons.append({"factor": "RSI (14)", "bias": "BEARISH", "detail": f"RSI at {rsi:.1f} reflects downward momentum pressure."})
        elif rsi <= 25:
            score -= 0.6
            reasons.append({"factor": "RSI (14)", "bias": "CAUTION", "detail": f"RSI at {rsi:.1f} is deeply oversold; bounce risk elevated."})
        else:
            reasons.append({"factor": "RSI (14)", "bias": "NEUTRAL", "detail": f"RSI at {rsi:.1f} sits in balanced neutral zone (45–55)."})

    # 3. MACD (weight 1.5)
    macd_h = ind.get("macd_hist")
    macd_cross = ind.get("macd_crossover", "None")
    if macd_h is not None:
        max_score += 1.5
        if macd_cross == "Bullish Crossover":
            score += 1.5
            reasons.append({"factor": "MACD", "bias": "BULLISH", "detail": "Fresh bullish MACD signal-line crossover detected."})
        elif macd_cross == "Bearish Crossover":
            score -= 1.5
            reasons.append({"factor": "MACD", "bias": "BEARISH", "detail": "Fresh bearish MACD signal-line crossover detected."})
        elif macd_h > 0:
            score += 1.0
            reasons.append({"factor": "MACD", "bias": "BULLISH", "detail": f"Positive MACD histogram ({macd_h:.4f})."})
        else:
            score -= 1.0
            reasons.append({"factor": "MACD", "bias": "BEARISH", "detail": f"Negative MACD histogram ({macd_h:.4f})."})

    # 4. Volume confirmation (weight 1.0)
    vol_ratio = ind.get("volume_ratio")
    roc = ind.get("roc_10_pct")
    if vol_ratio is not None and roc is not None:
        max_score += 1.0
        if vol_ratio >= 1.25 and roc > 0:
            score += 1.0
            reasons.append({"factor": "Volume Confirmation", "bias": "BULLISH", "detail": f"Volume {vol_ratio:.2f}x average confirms +{roc:.2f}% move."})
        elif vol_ratio >= 1.25 and roc < 0:
            score -= 1.0
            reasons.append({"factor": "Volume Confirmation", "bias": "BEARISH", "detail": f"Volume {vol_ratio:.2f}x average confirms {roc:.2f}% selling."})
        else:
            reasons.append({"factor": "Volume Confirmation", "bias": "NEUTRAL", "detail": f"Volume {vol_ratio:.2f}x 20-bar average (no surge)."})

    # 5. Price momentum (ROC 10) (weight 1.0)
    if roc is not None:
        max_score += 1.0
        if roc >= 1.5:
            score += 1.0
            reasons.append({"factor": "Price Momentum", "bias": "BULLISH", "detail": f"10-bar ROC at +{roc:.2f}% shows positive velocity."})
        elif roc <= -1.5:
            score -= 1.0
            reasons.append({"factor": "Price Momentum", "bias": "BEARISH", "detail": f"10-bar ROC at {roc:.2f}% shows negative velocity."})
        else:
            reasons.append({"factor": "Price Momentum", "bias": "NEUTRAL", "detail": f"10-bar ROC at {roc:+.2f}% is subdued."})

    # 6. Multi-timeframe confirmation (weight 1.5)
    htf_trend = None
    if htf_ta_result:
        htf_ind = htf_ta_result["indicators"]
        hp = float(htf_ta_result["price"])
        he20 = htf_ind.get("ema_20")
        he50 = htf_ind.get("ema_50")
        max_score += 1.5
        if he20 and he50:
            if hp > he20 > he50:
                score += 1.5
                htf_trend = "BULLISH"
                reasons.append({"factor": f"HTF ({htf_ta_result['interval']})", "bias": "BULLISH", "detail": f"Higher timeframe ({htf_ta_result['interval']}) confirms bullish alignment."})
            elif hp < he20 < he50:
                score -= 1.5
                htf_trend = "BEARISH"
                reasons.append({"factor": f"HTF ({htf_ta_result['interval']})", "bias": "BEARISH", "detail": f"Higher timeframe ({htf_ta_result['interval']}) confirms bearish alignment."})
            else:
                htf_trend = "SIDEWAYS"
                reasons.append({"factor": f"HTF ({htf_ta_result['interval']})", "bias": "NEUTRAL", "detail": f"Higher timeframe ({htf_ta_result['interval']}) is mixed/sideways."})

    norm = (score / max_score) if max_score > 0 else 0.0
    if norm >= 0.58:
        regime = "STRONG BULLISH"
    elif norm >= 0.20:
        regime = "BULLISH"
    elif norm <= -0.58:
        regime = "STRONG BEARISH"
    elif norm <= -0.20:
        regime = "BEARISH"
    else:
        regime = "SIDEWAYS"

    vol_pct = ind.get("volatility_annualized_pct")
    volatility_note = "Elevated volatility" if (vol_pct and vol_pct > 55) else "Moderate/contained volatility"

    return {
        "symbol": ta_result["symbol"],
        "interval": ta_result["interval"],
        "trend": regime,
        "trend_score": round(norm * 100.0, 1),  # -100 to +100
        "strength_pct": round(min(100.0, abs(norm) * 100.0), 1),
        "volatility_state": volatility_note,
        "higher_timeframe": htf_ta_result["interval"] if htf_ta_result else None,
        "higher_timeframe_trend": htf_trend,
        "reasons": reasons,
        "timestamp": ta_result["latest_timestamp"],
    }


def generate_trading_signal(
    symbol: str,
    interval: str,
    price: float,
    ta_result: dict[str, Any],
    trend_result: dict[str, Any],
    prediction_result: dict[str, Any],
    risk_result: dict[str, Any],
    provider: str,
    feed_type: str,
) -> dict[str, Any]:
    """Generate calibrated BUY / SELL / HOLD / NO SIGNAL combining TA, ML, trend, volume & risk."""
    ind = ta_result["indicators"]
    trend = trend_result["trend"]
    trend_score = float(trend_result["trend_score"])  # -100..+100
    risk_level = risk_result["risk_level"]

    # Ensemble ML probability (only when models are genuinely trained & ready!)
    ml_ready = prediction_result.get("status") == "ready"
    ens = prediction_result.get("ensemble") or {}
    prob_up = float(ens["prob_up"]) if ml_ready and ens.get("prob_up") is not None else None
    prob_down = float(ens["prob_down"]) if ml_ready and ens.get("prob_down") is not None else None
    prob_sideways = float(ens["prob_sideways"]) if ml_ready and ens.get("prob_sideways") is not None else None

    # Composite directional score (-100..+100)
    ta_component = trend_score  # already -100..+100
    if ml_ready and prob_up is not None and prob_down is not None:
        ml_component = (prob_up - prob_down) * 100.0
        # Blend 55% TA/trend + 45% ML ensemble (conservative calibration)
        composite = 0.55 * ta_component + 0.45 * ml_component
        # Check disagreement penalty
        disagreement = (ta_component > 20 and ml_component < -12) or (ta_component < -20 and ml_component > 12)
    else:
        ml_component = 0.0
        composite = ta_component * 0.85  # cap confidence without ML consensus
        disagreement = False

    # Poor data quality check
    bars = ta_result.get("bars_analyzed", 0)
    if bars < 30:
        return {
            "symbol": symbol,
            "interval": interval,
            "signal": "NO SIGNAL",
            "trend": trend,
            "price": round(price, 4),
            "calibrated_confidence": 0.0,
            "risk_level": risk_level,
            "model_probabilities": None,
            "supporting_indicators": ["Insufficient historical bars (<30) for reliable signal generation."],
            "invalidation_condition": "Await more verified OHLCV bars.",
            "explanation": "Data quality check failed: insufficient historical candle depth to issue an actionable signal.",
            "provider": provider,
            "feed_type": feed_type,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
            "disclaimer": "Analytical signal only. Probabilities are NOT guaranteed profitability.",
        }

    # Signal decision thresholds (strictly conservative!)
    if disagreement:
        signal = "HOLD"
    elif composite >= 28.0:
        signal = "BUY"
    elif composite <= -28.0:
        signal = "SELL"
    else:
        signal = "HOLD"

    # Confidence calibration (clamped realistically between 35% and 82% — never claims 99% certainty!)
    raw_conf = 42.0 + min(38.0, abs(composite) * 0.65)
    if not ml_ready:
        raw_conf *= 0.88
    if disagreement:
        raw_conf = min(raw_conf, 48.0)
    if risk_level == "EXTREME":
        raw_conf *= 0.82
    calibrated_conf = round(max(25.0, min(82.0, raw_conf)), 1)

    supporting: list[str] = []
    rsi = ind.get("rsi_14")
    if rsi is not None:
        supporting.append(f"RSI(14): {rsi:.1f} ({ind.get('rsi_state')})")
    if ind.get("macd_crossover"):
        supporting.append(f"MACD: {ind['macd_crossover']}")
    if ind.get("ema_20") and ind.get("ema_50"):
        supporting.append(f"EMA20 ({ind['ema_20']:.2f}) vs EMA50 ({ind['ema_50']:.2f})")
    if ind.get("volume_ratio") is not None:
        supporting.append(f"Volume: {ind['volume_ratio']:.2f}x 20-bar avg ({ind.get('volume_state')})")
    if ml_ready and prob_up is not None:
        supporting.append(f"ML Ensemble: UP {prob_up*100:.1f}% / DOWN {prob_down*100:.1f}% / FLAT {prob_sideways*100:.1f}%")
    else:
        supporting.append("ML Ensemble: Not yet trained for this context (technical-only mode)")

    # Invalidation condition & expiry
    supports = ta_result.get("support_levels") or []
    resistances = ta_result.get("resistance_levels") or []
    if signal == "BUY":
        inv_level = supports[0] if supports else risk_result.get("suggested_atr_stop_loss")
        invalidation = f"Invalidated on sustained close below support/stop {inv_level}."
    elif signal == "SELL":
        inv_level = resistances[0] if resistances else round(price + 1.5 * float(risk_result.get("atr_14", 0)), 4)
        invalidation = f"Invalidated on sustained close above resistance {inv_level}."
    else:
        invalidation = "Re-evaluate on breakout above nearest resistance or breakdown below support."

    ttl_hours = {"1m": 0.25, "5m": 0.5, "15m": 1, "30m": 2, "1h": 4, "4h": 12, "1d": 24, "1wk": 72}.get(interval, 4)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=ttl_hours)

    if disagreement:
        explanation = (
            f"HOLD issued for {symbol} ({interval}) because technical trend ({trend}, score {ta_component:+.1f}) "
            f"disagrees with ML ensemble directional skew ({ml_component:+.1f}). Waiting for alignment reduces whipsaw risk."
        )
    else:
        ml_clause = (
            f"ML ensemble estimates {prob_up*100:.1f}% upward vs {prob_down*100:.1f}% downward probability. "
            if ml_ready and prob_up is not None
            else "ML models are not currently trained for this horizon, so confidence is conservatively capped. "
        )
        explanation = (
            f"{signal} signal for {symbol} on {interval} timeframe. Trend engine classifies the market as {trend} "
            f"(composite score {composite:+.1f}). {ml_clause}"
            f"Risk level is {risk_level} (annualized vol {risk_result['historical_volatility_annualized_pct']:.1f}%). "
            f"Calibrated confidence is {calibrated_conf:.1f}% — prediction probabilities never guarantee profit."
        )

    return {
        "symbol": symbol,
        "interval": interval,
        "signal": signal,
        "trend": trend,
        "price": round(price, 4),
        "calibrated_confidence": calibrated_conf,
        "composite_score": round(composite, 1),
        "risk_level": risk_level,
        "model_probabilities": (
            {"prob_up": round(prob_up, 4), "prob_down": round(prob_down, 4), "prob_sideways": round(prob_sideways, 4)}
            if ml_ready and prob_up is not None
            else None
        ),
        "ml_ready": ml_ready,
        "supporting_indicators": supporting,
        "invalidation_condition": invalidation,
        "explanation": explanation,
        "provider": provider,
        "feed_type": feed_type,
        "generated_at": now.isoformat(),
        "expires_at": expires.isoformat(),
        "disclaimer": "Educational & analytical signal only — not investment advice.",
    }
