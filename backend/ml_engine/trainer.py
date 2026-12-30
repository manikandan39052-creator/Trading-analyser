"""Chronological walk-forward trainer for XGBoost, LSTM, and Random Forest models.

Trains ONLY on verified historical OHLCV bars fetched from configured providers.
No future data leakage: scaler is fit inside each chronological training split.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score, log_loss
from sklearn.preprocessing import RobustScaler
from torch.utils.data import DataLoader, TensorDataset
from xgboost import XGBClassifier

from config import MODEL_DIR
from database.db import SessionLocal, init_db
from database.models import ModelVersion
from market_providers.manager import market_manager
from ml_engine.features import FEATURE_COLUMNS, build_labeled_dataset
from ml_engine.lstm_net import MarketLSTM
from technical_analysis.engine import candles_to_dataframe

logger = logging.getLogger(__name__)

SEQ_LEN = 20
HORIZON_BARS = 6
THRESHOLD_PCT = 0.45
TRAINING_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]


def _make_sequences(X: np.ndarray, y_cls: np.ndarray, y_ret: np.ndarray, seq_len: int = SEQ_LEN):
    xs, yc, yr = [], [], []
    for i in range(seq_len, len(X)):
        xs.append(X[i - seq_len : i])
        yc.append(y_cls[i])
        yr.append(y_ret[i])
    return np.asarray(xs, dtype=np.float32), np.asarray(yc, dtype=np.int64), np.asarray(yr, dtype=np.float32)


def _walk_forward_splits(n: int, n_folds: int = 3) -> list[tuple[slice, slice]]:
    """Expanding chronological walk-forward folds."""
    splits = []
    min_train = int(n * 0.50)
    remaining = n - min_train
    fold_size = max(1, remaining // n_folds)
    for k in range(n_folds):
        tr_end = min_train + k * fold_size
        va_end = min(n, tr_end + fold_size)
        if va_end - tr_end < 15:
            continue
        splits.append((slice(0, tr_end), slice(tr_end, va_end)))
    return splits


def _directional_hit_rate(y_true: np.ndarray, probs: np.ndarray) -> float:
    """Hit rate strictly on non-sideways confident calls (UP vs DOWN)."""
    mask = y_true != 1
    if mask.sum() == 0:
        return 0.0
    pred_dir = np.where(probs[mask, 2] >= probs[mask, 0], 2, 0)
    return float(np.mean(pred_dir == y_true[mask]))


def _train_lstm(
    X_tr: np.ndarray,
    yc_tr: np.ndarray,
    yr_tr: np.ndarray,
    X_va: np.ndarray,
    yc_va: np.ndarray,
    yr_va: np.ndarray,
    epochs: int = 12,
    lr: float = 1e-3,
) -> tuple[MarketLSTM, dict[str, float]]:
    torch.manual_seed(42)
    device = torch.device("cpu")
    model = MarketLSTM(input_size=X_tr.shape[2], hidden_size=48, num_layers=2, dropout=0.25).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    ce = nn.CrossEntropyLoss()
    mse = nn.SmoothL1Loss()

    ds = TensorDataset(torch.from_numpy(X_tr), torch.from_numpy(yc_tr), torch.from_numpy(yr_tr))
    loader = DataLoader(ds, batch_size=64, shuffle=False)  # chronological order

    model.train()
    for _ in range(epochs):
        for bx, byc, byr in loader:
            opt.zero_grad()
            logits, pr = model(bx)
            loss = ce(logits, byc) + 0.15 * mse(pr, byr)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()

    model.eval()
    with torch.no_grad():
        logits, pr = model(torch.from_numpy(X_va))
        probs = torch.softmax(logits, dim=-1).numpy()
        preds = np.argmax(probs, axis=1)
        ret_mae = float(np.mean(np.abs(pr.numpy() - yr_va)))

    metrics = {
        "accuracy": round(float(accuracy_score(yc_va, preds)), 4),
        "macro_f1": round(float(f1_score(yc_va, preds, average="macro", zero_division=0)), 4),
        "log_loss": round(float(log_loss(yc_va, probs, labels=[0, 1, 2])), 4),
        "directional_hit_rate": round(_directional_hit_rate(yc_va, probs), 4),
        "return_mae_pct": round(ret_mae, 4),
    }
    return model, metrics


def _persist_model_version(name: str, version: str, symbols: list[str], interval: str, samples: int, metrics: dict[str, Any], folds: int, path: Path) -> None:
    session = SessionLocal()
    try:
        # Deactivate prior versions for this model name
        session.query(ModelVersion).filter(ModelVersion.model_name == name).update({"is_active": False})
        row = ModelVersion(
            model_name=name,
            version=version,
            trained_on_symbols=symbols,
            interval=interval,
            horizon_bars=HORIZON_BARS,
            samples_count=samples,
            accuracy=metrics.get("accuracy"),
            macro_f1=metrics.get("macro_f1"),
            log_loss=metrics.get("log_loss"),
            directional_hit_rate=metrics.get("directional_hit_rate"),
            walk_forward_folds=folds,
            metrics_json=metrics,
            artifact_path=str(path),
            is_active=True,
        )
        session.add(row)
        session.commit()
    except Exception as exc:
        session.rollback()
        logger.warning("Could not persist model_version %s: %s", version, exc)
    finally:
        session.close()


async def train_all_models(symbols: list[str] | None = None, interval: str = "1h", limit: int = 1000) -> dict[str, Any]:
    """Fetch real historical OHLCV data, run walk-forward validation, and persist all 3 models."""
    init_db()
    target_symbols = symbols or TRAINING_SYMBOLS
    xs_list, yc_list, yr_list, seq_xs, seq_yc, seq_yr = [], [], [], [], [], []
    used_symbols: list[str] = []

    for sym in target_symbols:
        try:
            candles, provider, _ = await market_manager.get_history(sym, interval=interval, limit=limit, persist=True)
            if len(candles) < 150:
                logger.warning("Skipping %s: only %d candles available", sym, len(candles))
                continue
            df = candles_to_dataframe(candles)
            X_sym, yc_sym, yr_sym = build_labeled_dataset(df, interval=interval, horizon_bars=HORIZON_BARS, threshold_pct=THRESHOLD_PCT)
            if len(X_sym) < 100:
                continue
            xs_list.append(X_sym)
            yc_list.append(yc_sym)
            yr_list.append(yr_sym)
            used_symbols.append(sym)
            logger.info("Loaded %d labeled samples from %s via %s", len(X_sym), sym, provider)
        except Exception as exc:
            logger.warning("Failed to fetch training data for %s: %s", sym, exc)

    if not xs_list:
        raise RuntimeError("Could not fetch historical OHLCV data from any provider for ML training.")

    # Stack chronologically per symbol (split per symbol first to preserve time order!)
    train_X_parts, val_X_parts = [], []
    train_yc_parts, val_yc_parts = [], []
    train_yr_parts, val_yr_parts = [], []
    wf_folds_metrics_xgb, wf_folds_metrics_rf = [], []

    for X_sym, yc_sym, yr_sym in zip(xs_list, yc_list, yr_list):
        n = len(X_sym)
        split_idx = int(n * 0.8)
        train_X_parts.append(X_sym.iloc[:split_idx])
        val_X_parts.append(X_sym.iloc[split_idx:])
        train_yc_parts.append(yc_sym.iloc[:split_idx])
        val_yc_parts.append(yc_sym.iloc[split_idx:])
        train_yr_parts.append(yr_sym.iloc[:split_idx])
        val_yr_parts.append(yr_sym.iloc[split_idx:])

    X_train_df = pd.concat(train_X_parts, ignore_index=True)
    X_val_df = pd.concat(val_X_parts, ignore_index=True)
    yc_train = pd.concat(train_yc_parts, ignore_index=True).to_numpy()
    yc_val = pd.concat(val_yc_parts, ignore_index=True).to_numpy()
    yr_train = pd.concat(train_yr_parts, ignore_index=True).to_numpy()
    yr_val = pd.concat(val_yr_parts, ignore_index=True).to_numpy()

    # Fit scaler ONLY on training split
    scaler = RobustScaler()
    X_train_sc = np.clip(scaler.fit_transform(X_train_df.to_numpy(dtype=np.float32)), -8.0, 8.0)
    X_val_sc = np.clip(scaler.transform(X_val_df.to_numpy(dtype=np.float32)), -8.0, 8.0)

    # Walk-forward validation on first asset's full timeline for honest temporal eval
    ref_X = xs_list[0].to_numpy(dtype=np.float32)
    ref_y = yc_list[0].to_numpy()
    splits = _walk_forward_splits(len(ref_X), n_folds=3)
    for tr_sl, va_sl in splits:
        wf_sc = RobustScaler()
        wx_tr = np.clip(wf_sc.fit_transform(ref_X[tr_sl]), -8.0, 8.0)
        wx_va = np.clip(wf_sc.transform(ref_X[va_sl]), -8.0, 8.0)
        wy_tr, wy_va = ref_y[tr_sl], ref_y[va_sl]
        if len(np.unique(wy_tr)) < 3:
            continue
        tmp_xgb = XGBClassifier(
            n_estimators=120,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.85,
            colsample_bytree=0.8,
            objective="multi:softprob",
            num_class=3,
            eval_metric="mlogloss",
            random_state=42,
            n_jobs=2,
        )
        tmp_xgb.fit(wx_tr, wy_tr)
        wp = tmp_xgb.predict_proba(wx_va)
        wf_folds_metrics_xgb.append(accuracy_score(wy_va, np.argmax(wp, axis=1)))

        tmp_rf = RandomForestClassifier(n_estimators=120, max_depth=8, min_samples_leaf=5, random_state=42, n_jobs=2)
        tmp_rf.fit(wx_tr, wy_tr)
        wp_rf = tmp_rf.predict_proba(wx_va)
        wf_folds_metrics_rf.append(accuracy_score(wy_va, np.argmax(wp_rf, axis=1)))

    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    total_samples = len(X_train_sc) + len(X_val_sc)

    # Save shared scaler + feature metadata
    scaler_path = MODEL_DIR / "scaler.joblib"
    joblib.dump({"scaler": scaler, "feature_columns": FEATURE_COLUMNS, "seq_len": SEQ_LEN, "horizon_bars": HORIZON_BARS, "threshold_pct": THRESHOLD_PCT}, scaler_path)

    # 1. XGBoost
    xgb_model = XGBClassifier(
        n_estimators=180,
        max_depth=4,
        learning_rate=0.04,
        subsample=0.85,
        colsample_bytree=0.8,
        reg_lambda=1.5,
        objective="multi:softprob",
        num_class=3,
        eval_metric="mlogloss",
        random_state=42,
        n_jobs=2,
    )
    xgb_model.fit(X_train_sc, yc_train, eval_set=[(X_val_sc, yc_val)], verbose=False)
    xgb_probs = xgb_model.predict_proba(X_val_sc)
    xgb_preds = np.argmax(xgb_probs, axis=1)
    xgb_metrics = {
        "accuracy": round(float(accuracy_score(yc_val, xgb_preds)), 4),
        "macro_f1": round(float(f1_score(yc_val, xgb_preds, average="macro", zero_division=0)), 4),
        "log_loss": round(float(log_loss(yc_val, xgb_probs, labels=[0, 1, 2])), 4),
        "directional_hit_rate": round(_directional_hit_rate(yc_val, xgb_probs), 4),
        "walk_forward_mean_acc": round(float(np.mean(wf_folds_metrics_xgb)), 4) if wf_folds_metrics_xgb else None,
        "val_samples": int(len(yc_val)),
        "class_distribution_val": {str(k): int(np.sum(yc_val == k)) for k in (0, 1, 2)},
    }
    xgb_ver = f"xgboost_v{ts_tag}"
    xgb_path = MODEL_DIR / "xgboost.joblib"
    joblib.dump({"model": xgb_model, "version": xgb_ver, "metrics": xgb_metrics}, xgb_path)
    _persist_model_version("xgboost", xgb_ver, used_symbols, interval, total_samples, xgb_metrics, len(wf_folds_metrics_xgb), xgb_path)

    # 2. Random Forest
    rf_model = RandomForestClassifier(
        n_estimators=220,
        max_depth=9,
        min_samples_leaf=5,
        class_weight="balanced_subsample",
        random_state=42,
        n_jobs=2,
    )
    rf_model.fit(X_train_sc, yc_train)
    rf_probs = rf_model.predict_proba(X_val_sc)
    rf_preds = np.argmax(rf_probs, axis=1)
    rf_metrics = {
        "accuracy": round(float(accuracy_score(yc_val, rf_preds)), 4),
        "macro_f1": round(float(f1_score(yc_val, rf_preds, average="macro", zero_division=0)), 4),
        "log_loss": round(float(log_loss(yc_val, rf_probs, labels=[0, 1, 2])), 4),
        "directional_hit_rate": round(_directional_hit_rate(yc_val, rf_probs), 4),
        "walk_forward_mean_acc": round(float(np.mean(wf_folds_metrics_rf)), 4) if wf_folds_metrics_rf else None,
        "val_samples": int(len(yc_val)),
    }
    rf_ver = f"rf_v{ts_tag}"
    rf_path = MODEL_DIR / "random_forest.joblib"
    joblib.dump({"model": rf_model, "version": rf_ver, "metrics": rf_metrics}, rf_path)
    _persist_model_version("random_forest", rf_ver, used_symbols, interval, total_samples, rf_metrics, len(wf_folds_metrics_rf), rf_path)

    # 3. PyTorch LSTM (build sequences per symbol to avoid cross-symbol boundaries!)
    for X_sym, yc_sym, yr_sym in zip(xs_list, yc_list, yr_list):
        sc_arr = np.clip(scaler.transform(X_sym.to_numpy(dtype=np.float32)), -8.0, 8.0)
        sx, syc, syr = _make_sequences(sc_arr, yc_sym.to_numpy(), yr_sym.to_numpy(), SEQ_LEN)
        if len(sx) > 30:
            seq_xs.append(sx)
            seq_yc.append(syc)
            seq_yr.append(syr)

    tr_sx, va_sx, tr_syc, va_syc, tr_syr, va_syr = [], [], [], [], [], []
    for sx, syc, syr in zip(seq_xs, seq_yc, seq_yr):
        sp = int(len(sx) * 0.8)
        tr_sx.append(sx[:sp])
        va_sx.append(sx[sp:])
        tr_syc.append(syc[:sp])
        va_syc.append(syc[sp:])
        tr_syr.append(syr[:sp])
        va_syr.append(syr[sp:])

    lstm_model, lstm_metrics = _train_lstm(
        np.concatenate(tr_sx),
        np.concatenate(tr_syc),
        np.concatenate(tr_syr),
        np.concatenate(va_sx),
        np.concatenate(va_syc),
        np.concatenate(va_syr),
        epochs=14,
    )
    lstm_metrics["val_samples"] = int(sum(len(x) for x in va_syc))
    lstm_ver = f"lstm_v{ts_tag}"
    lstm_path = MODEL_DIR / "lstm.pt"
    torch.save(
        {
            "state_dict": lstm_model.state_dict(),
            "input_size": len(FEATURE_COLUMNS),
            "hidden_size": 48,
            "num_layers": 2,
            "seq_len": SEQ_LEN,
            "version": lstm_ver,
            "metrics": lstm_metrics,
        },
        lstm_path,
    )
    _persist_model_version("lstm", lstm_ver, used_symbols, interval, total_samples, lstm_metrics, 1, lstm_path)

    manifest = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "symbols": used_symbols,
        "interval": interval,
        "horizon_bars": HORIZON_BARS,
        "threshold_pct": THRESHOLD_PCT,
        "total_samples": total_samples,
        "models": {
            "xgboost": {"version": xgb_ver, "metrics": xgb_metrics},
            "random_forest": {"version": rf_ver, "metrics": rf_metrics},
            "lstm": {"version": lstm_ver, "metrics": lstm_metrics},
        },
        "disclaimer": "Out-of-sample walk-forward metrics on historical data do not guarantee future performance.",
    }
    (MODEL_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    result = asyncio.run(train_all_models())
    print(json.dumps(result, indent=2))
