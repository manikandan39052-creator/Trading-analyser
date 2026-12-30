"""Strictly causal feature engineering for ML market direction & return models.

CRITICAL: Every feature at row t uses ONLY information available at or before bar t.
Targets use shift(-horizon) and are dropped cleanly before live inference.
"""

import numpy as np
import pandas as pd

from technical_analysis.engine import calculate_indicators_df

FEATURE_COLUMNS = [
    "rsi_14",
    "macd_norm",
    "macd_signal_norm",
    "macd_hist_norm",
    "ema9_dist",
    "ema20_dist",
    "ema50_dist",
    "ema9_20_spread",
    "ema20_50_spread",
    "sma20_dist",
    "sma50_dist",
    "bb_pos",
    "bb_width",
    "atr_pct",
    "vwap_dist",
    "vol_ratio_clip",
    "ret_1",
    "ret_3",
    "ret_5",
    "ret_10",
    "vol_10",
    "vol_20",
    "roc_10_pct",
    "candle_body_pct",
    "upper_wick_pct",
    "lower_wick_pct",
]

# Class labels: 0 = DOWN, 1 = SIDEWAYS, 2 = UP
CLASS_NAMES = {0: "DOWN", 1: "SIDEWAYS", 2: "UP"}


def build_feature_frame(df_ohlcv: pd.DataFrame, interval: str = "1h") -> pd.DataFrame:
    """Transform OHLCV DataFrame into scale-invariant, strictly causal ML features."""
    df = calculate_indicators_df(df_ohlcv, interval=interval)
    close = df["close"].replace(0, np.nan)
    feats = pd.DataFrame(index=df.index)

    feats["rsi_14"] = (df["rsi_14"] - 50.0) / 50.0  # normalized -1..+1
    feats["macd_norm"] = (df["macd"] / close) * 100.0
    feats["macd_signal_norm"] = (df["macd_signal"] / close) * 100.0
    feats["macd_hist_norm"] = (df["macd_hist"] / close) * 100.0

    feats["ema9_dist"] = (close / df["ema_9"] - 1.0) * 100.0
    feats["ema20_dist"] = (close / df["ema_20"] - 1.0) * 100.0
    feats["ema50_dist"] = (close / df["ema_50"] - 1.0) * 100.0
    feats["ema9_20_spread"] = (df["ema_9"] / df["ema_20"] - 1.0) * 100.0
    feats["ema20_50_spread"] = (df["ema_20"] / df["ema_50"] - 1.0) * 100.0
    feats["sma20_dist"] = (close / df["sma_20"] - 1.0) * 100.0
    feats["sma50_dist"] = (close / df["sma_50"] - 1.0) * 100.0

    bb_span = (df["bb_upper"] - df["bb_lower"]).replace(0, np.nan)
    feats["bb_pos"] = (close - df["bb_lower"]) / bb_span
    feats["bb_width"] = df["bb_width"] * 100.0
    feats["atr_pct"] = df["atr_pct"]
    feats["vwap_dist"] = (close / df["vwap"] - 1.0) * 100.0
    feats["vol_ratio_clip"] = df["vol_ratio"].clip(0, 5).fillna(1.0)

    feats["ret_1"] = close.pct_change(1) * 100.0
    feats["ret_3"] = close.pct_change(3) * 100.0
    feats["ret_5"] = close.pct_change(5) * 100.0
    feats["ret_10"] = close.pct_change(10) * 100.0

    log_ret = np.log(close / close.shift(1).replace(0, np.nan))
    feats["vol_10"] = log_ret.rolling(10).std() * 100.0
    feats["vol_20"] = log_ret.rolling(20).std() * 100.0
    feats["roc_10_pct"] = df["roc_10"]

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    feats["candle_body_pct"] = (df["close"] - df["open"]) / close * 100.0
    feats["upper_wick_pct"] = (df["high"] - df[["open", "close"]].max(axis=1)) / candle_range
    feats["lower_wick_pct"] = (df[["open", "close"]].min(axis=1) - df["low"]) / candle_range

    feats = feats.replace([np.inf, -np.inf], np.nan)
    return feats[FEATURE_COLUMNS]


def build_labeled_dataset(
    df_ohlcv: pd.DataFrame,
    interval: str = "1h",
    horizon_bars: int = 6,
    threshold_pct: float = 0.45,
) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Return (X_features, y_class, y_future_return_pct) aligned chronologically."""
    feats = build_feature_frame(df_ohlcv, interval=interval)
    future_ret_pct = (df_ohlcv["close"].shift(-horizon_bars) / df_ohlcv["close"] - 1.0) * 100.0

    y_class = pd.Series(1, index=feats.index, dtype=int)  # SIDEWAYS
    y_class = y_class.where(~(future_ret_pct > threshold_pct), 2)  # UP
    y_class = y_class.where(~(future_ret_pct < -threshold_pct), 0)  # DOWN

    valid = feats.notna().all(axis=1) & future_ret_pct.notna()
    return feats[valid].copy(), y_class[valid].copy(), future_ret_pct[valid].copy()
