"""Quantitative technical analysis engine implementing all 15 required indicators.

Indicators:
1. RSI (14)        2. MACD (12, 26, 9)   3. EMA 9         4. EMA 20
5. EMA 50          6. EMA 200            7. SMA (20/50/200)
8. Bollinger Bands 9. ATR (14)           10. VWAP         11. OBV
12. Support & Resistance                 13. Volume Analysis
14. Price Momentum (ROC / Mom)           15. Historical Volatility
"""

import math
from typing import Any, Optional

import numpy as np
import pandas as pd

from market_providers.base import Candle


def _safe(val: Any, digits: int = 4) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, digits)
    except (TypeError, ValueError):
        return None


def _series_tail(s: pd.Series, count: int = 120, digits: int = 4) -> list[Optional[float]]:
    vals = s.tail(count).tolist()
    return [_safe(v, digits) for v in vals]


def candles_to_dataframe(candles: list[Candle]) -> pd.DataFrame:
    rows = [
        {
            "timestamp": c.timestamp,
            "open_time_ms": c.open_time_ms,
            "open": c.open,
            "high": c.high,
            "low": c.low,
            "close": c.close,
            "volume": c.volume,
        }
        for c in candles
    ]
    df = pd.DataFrame(rows)
    return df.sort_values("open_time_ms").reset_index(drop=True)


def compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    # Wilder's smoothing (EWM with alpha=1/period)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    # Where avg_loss == 0 and avg_gain > 0 -> RSI 100; both 0 -> 50
    rsi = rsi.where(~((avg_loss == 0) & (avg_gain > 0)), 100.0)
    rsi = rsi.where(~((avg_loss == 0) & (avg_gain == 0)), 50.0)
    return rsi


def compute_support_resistance(df: pd.DataFrame, lookback: int = 120) -> tuple[list[float], list[float]]:
    """Detect clustered swing highs/lows as support and resistance levels."""
    sub = df.tail(lookback).reset_index(drop=True)
    n = len(sub)
    if n < 10:
        return [], []
    last_close = float(sub["close"].iloc[-1])
    window = 3 if n >= 20 else 2
    swing_highs: list[float] = []
    swing_lows: list[float] = []
    highs = sub["high"].values
    lows = sub["low"].values

    for i in range(window, n - window):
        if highs[i] == max(highs[i - window : i + window + 1]):
            swing_highs.append(float(highs[i]))
        if lows[i] == min(lows[i - window : i + window + 1]):
            swing_lows.append(float(lows[i]))

    def cluster_levels(levels: list[float], tolerance_pct: float = 0.008) -> list[float]:
        if not levels:
            return []
        levels_sorted = sorted(levels)
        clusters: list[list[float]] = [[levels_sorted[0]]]
        for lv in levels_sorted[1:]:
            if abs(lv - clusters[-1][-1]) / max(clusters[-1][-1], 1e-9) <= tolerance_pct:
                clusters[-1].append(lv)
            else:
                clusters.append([lv])
        # Weight by touch count & recency
        return [round(sum(cl) / len(cl), 4) for cl in clusters]

    all_supports = cluster_levels([x for x in swing_lows if x <= last_close * 1.002])
    all_resistances = cluster_levels([x for x in swing_highs if x >= last_close * 0.998])

    # Fallback to period high/low if swings scarce
    if not all_supports:
        all_supports = [round(float(sub["low"].min()), 4)]
    if not all_resistances:
        all_resistances = [round(float(sub["high"].max()), 4)]

    # Sort closest first (top 3 each)
    supports = sorted(all_supports, key=lambda x: abs(last_close - x))[:3]
    resistances = sorted(all_resistances, key=lambda x: abs(last_close - x))[:3]
    return sorted(supports, reverse=True), sorted(resistances)


def annualization_factor(interval: str) -> float:
    return {
        "1m": 365 * 24 * 60,
        "5m": 365 * 24 * 12,
        "15m": 365 * 24 * 4,
        "30m": 365 * 24 * 2,
        "1h": 365 * 24,
        "4h": 365 * 6,
        "1d": 252,
        "1wk": 52,
    }.get(interval, 252)


def calculate_indicators_df(df: pd.DataFrame, interval: str = "1h") -> pd.DataFrame:
    """Attach all technical indicator columns to an OHLCV DataFrame (strictly causal)."""
    out = df.copy()
    close = out["close"]
    high = out["high"]
    low = out["low"]
    volume = out["volume"]

    # 1. RSI (14)
    out["rsi_14"] = compute_rsi(close, 14)

    # 2. MACD (12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    out["macd"] = ema12 - ema26
    out["macd_signal"] = out["macd"].ewm(span=9, adjust=False).mean()
    out["macd_hist"] = out["macd"] - out["macd_signal"]

    # 3-6. EMAs
    out["ema_9"] = close.ewm(span=9, adjust=False).mean()
    out["ema_20"] = close.ewm(span=20, adjust=False).mean()
    out["ema_50"] = close.ewm(span=50, adjust=False).mean()
    out["ema_200"] = close.ewm(span=200, adjust=False).mean() if len(out) >= 30 else np.nan

    # 7. SMAs
    out["sma_20"] = close.rolling(window=20).mean()
    out["sma_50"] = close.rolling(window=50).mean()
    out["sma_200"] = close.rolling(window=200).mean()

    # 8. Bollinger Bands (20, 2)
    bb_mid = close.rolling(window=20).mean()
    bb_std = close.rolling(window=20).std(ddof=0)
    out["bb_middle"] = bb_mid
    out["bb_upper"] = bb_mid + (2.0 * bb_std)
    out["bb_lower"] = bb_mid - (2.0 * bb_std)
    out["bb_width"] = (out["bb_upper"] - out["bb_lower"]) / bb_mid.replace(0, np.nan)

    # 9. ATR (14)
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    out["atr_14"] = tr.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    out["atr_pct"] = (out["atr_14"] / close.replace(0, np.nan)) * 100.0

    # 10. VWAP (rolling session-like window for intraday or cumulative for available chart)
    typical = (high + low + close) / 3.0
    cum_vol = volume.cumsum()
    out["vwap"] = (typical * volume).cumsum() / cum_vol.replace(0, np.nan)
    # Handle zero-volume forex indices gracefully
    out["vwap"] = out["vwap"].fillna(typical.expanding().mean())

    # 11. OBV (On-Balance Volume)
    direction = np.sign(close.diff().fillna(0.0))
    out["obv"] = (direction * volume).cumsum()

    # 13. Volume Analysis
    out["vol_sma_20"] = volume.rolling(window=20).mean()
    out["vol_ratio"] = volume / out["vol_sma_20"].replace(0, np.nan)

    # 14. Price Momentum & ROC (10)
    out["momentum_10"] = close - close.shift(10)
    out["roc_10"] = ((close - close.shift(10)) / close.shift(10).replace(0, np.nan)) * 100.0

    # 15. Volatility (20-period annualized log return std dev, in %)
    log_ret = np.log(close / close.shift(1).replace(0, np.nan))
    ann = math.sqrt(annualization_factor(interval))
    out["returns"] = close.pct_change()
    out["volatility"] = log_ret.rolling(window=20).std() * ann * 100.0

    return out


def analyze_technicals(candles: list[Candle], symbol: str, interval: str = "1h", chart_points: int = 120) -> dict[str, Any]:
    """Compute complete technical analysis summary + indicator series for charting."""
    if len(candles) < 15:
        raise ValueError(f"Insufficient candles ({len(candles)}) to calculate reliable technical indicators (min 15).")

    df = calculate_indicators_df(candles_to_dataframe(candles), interval=interval)
    last = df.iloc[-1]
    prev = df.iloc[-2]
    price = float(last["close"])
    supports, resistances = compute_support_resistance(df)

    # Signal interpretations per indicator
    rsi_val = _safe(last["rsi_14"], 2)
    rsi_state = "Neutral"
    if rsi_val is not None:
        if rsi_val >= 70:
            rsi_state = "Overbought"
        elif rsi_val >= 58:
            rsi_state = "Bullish"
        elif rsi_val <= 30:
            rsi_state = "Oversold"
        elif rsi_val <= 42:
            rsi_state = "Bearish"

    macd_val = _safe(last["macd"], 4)
    macd_sig = _safe(last["macd_signal"], 4)
    macd_hist = _safe(last["macd_hist"], 4)
    prev_hist = _safe(prev["macd_hist"], 4)
    macd_crossover = "None"
    if prev_hist is not None and macd_hist is not None:
        if prev_hist <= 0 and macd_hist > 0:
            macd_crossover = "Bullish Crossover"
        elif prev_hist >= 0 and macd_hist < 0:
            macd_crossover = "Bearish Crossover"
        elif macd_hist > 0:
            macd_crossover = "Bullish Momentum"
        elif macd_hist < 0:
            macd_crossover = "Bearish Momentum"

    vol_ratio = _safe(last["vol_ratio"], 2)
    vol_state = "Average"
    if vol_ratio is not None:
        if vol_ratio >= 2.0:
            vol_state = "Spike Breakout"
        elif vol_ratio >= 1.3:
            vol_state = "Elevated"
        elif vol_ratio < 0.7:
            vol_state = "Low"

    ema9 = _safe(last["ema_9"], 4)
    ema20 = _safe(last["ema_20"], 4)
    ema50 = _safe(last["ema_50"], 4)
    ema200 = _safe(last["ema_200"], 4) if len(df) >= 200 else None

    bb_up = _safe(last["bb_upper"], 4)
    bb_low = _safe(last["bb_lower"], 4)
    bb_pos = None
    if bb_up is not None and bb_low is not None and bb_up > bb_low:
        bb_pos = round((price - bb_low) / (bb_up - bb_low) * 100.0, 1)

    # Price change over available candle series
    first_close = float(df["close"].iloc[0])
    period_return_pct = round((price - first_close) / first_close * 100.0, 2) if first_close else 0.0

    # Summary counts of bullish / bearish / neutral checks
    bull_votes, bear_votes = 0, 0
    if rsi_val is not None:
        if rsi_val > 55 and rsi_val < 75:
            bull_votes += 1
        elif rsi_val < 45 and rsi_val > 25:
            bear_votes += 1
    if macd_hist is not None:
        if macd_hist > 0:
            bull_votes += 1
        elif macd_hist < 0:
            bear_votes += 1
    if ema9 and ema20:
        if ema9 > ema20:
            bull_votes += 1
        elif ema9 < ema20:
            bear_votes += 1
    if ema20 and ema50:
        if price > ema20 > ema50:
            bull_votes += 1
        elif price < ema20 < ema50:
            bear_votes += 1
    vwap_val = _safe(last["vwap"], 4)
    if vwap_val:
        if price > vwap_val:
            bull_votes += 1
        else:
            bear_votes += 1

    return {
        "symbol": symbol,
        "interval": interval,
        "bars_analyzed": len(df),
        "latest_timestamp": str(last["timestamp"]),
        "price": round(price, 4),
        "period_return_pct": period_return_pct,
        "indicators": {
            "rsi_14": rsi_val,
            "rsi_state": rsi_state,
            "macd": macd_val,
            "macd_signal": macd_sig,
            "macd_hist": macd_hist,
            "macd_crossover": macd_crossover,
            "ema_9": ema9,
            "ema_20": ema20,
            "ema_50": ema50,
            "ema_200": ema200,
            "sma_20": _safe(last["sma_20"], 4),
            "sma_50": _safe(last["sma_50"], 4),
            "sma_200": _safe(last["sma_200"], 4),
            "bb_upper": bb_up,
            "bb_middle": _safe(last["bb_middle"], 4),
            "bb_lower": bb_low,
            "bb_position_pct": bb_pos,
            "bb_width": _safe(last["bb_width"], 4),
            "atr_14": _safe(last["atr_14"], 4),
            "atr_pct": _safe(last["atr_pct"], 2),
            "vwap": vwap_val,
            "obv": _safe(last["obv"], 2),
            "volume": _safe(last["volume"], 2),
            "volume_sma_20": _safe(last["vol_sma_20"], 2),
            "volume_ratio": vol_ratio,
            "volume_state": vol_state,
            "momentum_10": _safe(last["momentum_10"], 4),
            "roc_10_pct": _safe(last["roc_10"], 2),
            "volatility_annualized_pct": _safe(last["volatility"], 2),
        },
        "support_levels": supports,
        "resistance_levels": resistances,
        "oscillator_summary": {
            "bullish_indicators": bull_votes,
            "bearish_indicators": bear_votes,
            "neutral_indicators": max(0, 5 - bull_votes - bear_votes),
        },
        "series": {
            "timestamps": df["timestamp"].tail(chart_points).tolist(),
            "ema_9": _series_tail(df["ema_9"], chart_points),
            "ema_20": _series_tail(df["ema_20"], chart_points),
            "ema_50": _series_tail(df["ema_50"], chart_points),
            "ema_200": _series_tail(df["ema_200"], chart_points) if len(df) >= 200 else [],
            "bb_upper": _series_tail(df["bb_upper"], chart_points),
            "bb_middle": _series_tail(df["bb_middle"], chart_points),
            "bb_lower": _series_tail(df["bb_lower"], chart_points),
            "vwap": _series_tail(df["vwap"], chart_points),
            "rsi_14": _series_tail(df["rsi_14"], chart_points, 2),
            "macd": _series_tail(df["macd"], chart_points),
            "macd_signal": _series_tail(df["macd_signal"], chart_points),
            "macd_hist": _series_tail(df["macd_hist"], chart_points),
        },
    }
