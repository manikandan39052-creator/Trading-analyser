"""Quantitative risk analysis and position sizing engine."""

import math
from typing import Any, Optional

import numpy as np
import pandas as pd

from market_providers.base import Candle
from technical_analysis.engine import annualization_factor, calculate_indicators_df, candles_to_dataframe


def compute_max_drawdown(closes: pd.Series) -> tuple[float, float]:
    """Return (max_drawdown_pct, current_drawdown_pct) as negative percentages."""
    if len(closes) < 2:
        return 0.0, 0.0
    running_max = closes.cummax()
    dd = (closes - running_max) / running_max.replace(0, np.nan) * 100.0
    return round(float(dd.min()), 2), round(float(dd.iloc[-1]), 2)


def compute_expected_shortfall(returns: pd.Series, confidence: float = 0.95) -> float:
    """Historical CVaR / Expected Shortfall at given confidence level (as % loss)."""
    clean = returns.dropna()
    if len(clean) < 10:
        return 0.0
    cutoff = np.percentile(clean, (1.0 - confidence) * 100.0)
    tail = clean[clean <= cutoff]
    if len(tail) == 0:
        return round(float(cutoff * 100.0), 3)
    return round(float(tail.mean() * 100.0), 3)


def compute_position_sizing(
    account_balance: float,
    risk_pct: float,
    entry_price: float,
    stop_loss_price: float,
    target_price: Optional[float] = None,
) -> dict[str, Any]:
    """Illustrative risk-based position sizing calculator (not financial advice)."""
    if account_balance <= 0 or risk_pct <= 0 or entry_price <= 0:
        raise ValueError("Account balance, risk %, and entry price must be positive.")
    risk_per_unit = abs(entry_price - stop_loss_price)
    if risk_per_unit <= 1e-9:
        raise ValueError("Stop-loss price must differ from entry price.")

    risk_amount = account_balance * (risk_pct / 100.0)
    units = risk_amount / risk_per_unit
    position_value = units * entry_price
    portfolio_allocation_pct = (position_value / account_balance) * 100.0

    rr_ratio = None
    potential_reward = None
    if target_price is not None and target_price > 0:
        reward_per_unit = abs(target_price - entry_price)
        rr_ratio = round(reward_per_unit / risk_per_unit, 2)
        potential_reward = round(units * reward_per_unit, 2)

    return {
        "account_balance": round(account_balance, 2),
        "risk_pct": round(risk_pct, 2),
        "max_risk_amount": round(risk_amount, 2),
        "entry_price": round(entry_price, 4),
        "stop_loss_price": round(stop_loss_price, 4),
        "target_price": round(target_price, 4) if target_price else None,
        "risk_per_unit": round(risk_per_unit, 4),
        "recommended_units": round(units, 6),
        "position_value": round(position_value, 2),
        "portfolio_allocation_pct": round(portfolio_allocation_pct, 2),
        "risk_reward_ratio": rr_ratio,
        "potential_reward": potential_reward,
        "disclaimer": "Illustrative calculation only — not financial advice. Always account for slippage, fees, and gap risk.",
    }


def analyze_risk(
    candles: list[Candle],
    symbol: str,
    interval: str = "1h",
    account_balance: float = 10000.0,
    risk_pct: float = 1.0,
    benchmark_candles: Optional[list[Candle]] = None,
    benchmark_symbol: Optional[str] = None,
) -> dict[str, Any]:
    if len(candles) < 20:
        raise ValueError("At least 20 candles required for risk analysis.")

    df = calculate_indicators_df(candles_to_dataframe(candles), interval=interval)
    close = df["close"]
    rets = close.pct_change().dropna()
    ann_factor = annualization_factor(interval)
    ann_vol = float(rets.std() * math.sqrt(ann_factor) * 100.0) if len(rets) > 2 else 0.0
    bar_vol = float(rets.std() * 100.0) if len(rets) > 2 else 0.0
    price = float(close.iloc[-1])
    atr = float(df["atr_14"].iloc[-1]) if pd.notna(df["atr_14"].iloc[-1]) else price * 0.015
    atr_pct = (atr / price * 100.0) if price else 0.0

    max_dd, curr_dd = compute_max_drawdown(close)
    es_95 = compute_expected_shortfall(rets, 0.95)
    var_95 = round(float(np.percentile(rets, 5) * 100.0), 3) if len(rets) >= 10 else 0.0

    # Sharpe-like risk-adjusted return over sample (assuming 0 risk-free rate for short windows)
    sharpe = 0.0
    if rets.std() > 1e-9:
        sharpe = round(float((rets.mean() / rets.std()) * math.sqrt(ann_factor)), 2)

    # Risk score (0..100) and classification
    risk_score = 0.0
    risk_score += min(40.0, ann_vol * 0.55)
    risk_score += min(30.0, abs(max_dd) * 0.8)
    risk_score += min(30.0, atr_pct * 7.5)
    risk_score = round(min(100.0, max(5.0, risk_score)), 1)

    if risk_score >= 75:
        risk_level = "EXTREME"
    elif risk_score >= 52:
        risk_level = "HIGH"
    elif risk_score >= 28:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    # Illustrative ATR-based stop-loss and 2R target (long bias)
    stop_loss = round(max(0.0001, price - 1.5 * atr), 4)
    target = round(price + 3.0 * atr, 4)
    sizing = compute_position_sizing(account_balance, risk_pct, price, stop_loss, target)

    # Optional correlation vs benchmark
    correlation = None
    if benchmark_candles and len(benchmark_candles) >= 20:
        b_df = candles_to_dataframe(benchmark_candles)
        merged = pd.merge(
            df[["open_time_ms", "close"]].rename(columns={"close": "asset_c"}),
            b_df[["open_time_ms", "close"]].rename(columns={"close": "bench_c"}),
            on="open_time_ms",
            how="inner",
        )
        if len(merged) >= 15:
            ar = merged["asset_c"].pct_change().dropna()
            br = merged["bench_c"].pct_change().dropna()
            corr_val = ar.corr(br)
            if pd.notna(corr_val):
                correlation = {"benchmark": benchmark_symbol, "pearson_r": round(float(corr_val), 3), "overlapping_bars": len(ar)}

    warnings: list[str] = []
    if risk_level in ("HIGH", "EXTREME"):
        warnings.append(f"Elevated volatility environment (annualized {ann_vol:.1f}%). Reduce position size.")
    if abs(max_dd) >= 15:
        warnings.append(f"Significant recent drawdown ({max_dd:.1f}%). Tight risk management advised.")
    if atr_pct >= 3.5:
        warnings.append(f"Wide per-bar ATR ({atr_pct:.2f}%) increases stop-out likelihood.")
    if sizing["portfolio_allocation_pct"] > 50:
        warnings.append(f"Illustrative stop distance yields {sizing['portfolio_allocation_pct']:.0f}% allocation; consider widening stop or reducing risk %.")

    return {
        "symbol": symbol,
        "interval": interval,
        "price": round(price, 4),
        "risk_score": risk_score,
        "risk_level": risk_level,
        "historical_volatility_annualized_pct": round(ann_vol, 2),
        "bar_volatility_pct": round(bar_vol, 3),
        "atr_14": round(atr, 4),
        "atr_pct": round(atr_pct, 2),
        "max_drawdown_pct": max_dd,
        "current_drawdown_pct": curr_dd,
        "var_95_pct": var_95,
        "expected_shortfall_95_pct": es_95,
        "sharpe_estimate": sharpe,
        "suggested_atr_stop_loss": stop_loss,
        "suggested_2r_target": target,
        "risk_reward_ratio": sizing["risk_reward_ratio"],
        "position_sizing": sizing,
        "correlation": correlation,
        "warnings": warnings,
    }
