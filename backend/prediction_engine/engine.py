"""Inference engine serving XGBoost, LSTM, and Random Forest predictions.

Never fabricates predictions: if trained artifacts are absent, returns status='model_not_ready'.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

import joblib
import numpy as np
import torch

from config import MODEL_DIR
from database.db import SessionLocal
from database.models import ModelPrediction
from market_providers.base import Candle
from ml_engine.features import FEATURE_COLUMNS, build_feature_frame
from ml_engine.lstm_net import MarketLSTM
from technical_analysis.engine import candles_to_dataframe

logger = logging.getLogger(__name__)


class PredictionEngine:
    def __init__(self) -> None:
        self._loaded = False
        self._scaler = None
        self._seq_len = 20
        self._horizon_bars = 6
        self._xgb_bundle: Optional[dict[str, Any]] = None
        self._rf_bundle: Optional[dict[str, Any]] = None
        self._lstm_bundle: Optional[dict[str, Any]] = None
        self._lstm_model: Optional[MarketLSTM] = None
        self._manifest: dict[str, Any] = {}

    def reload(self) -> None:
        self._loaded = False
        scaler_path = MODEL_DIR / "scaler.joblib"
        if not scaler_path.exists():
            return
        try:
            sc_bundle = joblib.load(scaler_path)
            self._scaler = sc_bundle["scaler"]
            self._seq_len = int(sc_bundle.get("seq_len", 20))
            self._horizon_bars = int(sc_bundle.get("horizon_bars", 6))

            xgb_path = MODEL_DIR / "xgboost.joblib"
            if xgb_path.exists():
                self._xgb_bundle = joblib.load(xgb_path)

            rf_path = MODEL_DIR / "random_forest.joblib"
            if rf_path.exists():
                self._rf_bundle = joblib.load(rf_path)

            lstm_path = MODEL_DIR / "lstm.pt"
            if lstm_path.exists():
                ckpt = torch.load(lstm_path, map_location="cpu", weights_only=False)
                net = MarketLSTM(
                    input_size=int(ckpt["input_size"]),
                    hidden_size=int(ckpt.get("hidden_size", 48)),
                    num_layers=int(ckpt.get("num_layers", 2)),
                )
                net.load_state_dict(ckpt["state_dict"])
                net.eval()
                self._lstm_model = net
                self._lstm_bundle = ckpt

            manifest_path = MODEL_DIR / "manifest.json"
            if manifest_path.exists():
                self._manifest = json.loads(manifest_path.read_text())

            self._loaded = bool(self._xgb_bundle or self._rf_bundle or self._lstm_model)
        except Exception as exc:
            logger.warning("Failed to load ML artifacts: %s", exc)
            self._loaded = False

    def is_ready(self) -> bool:
        if not self._loaded:
            self.reload()
        return self._loaded

    def manifest(self) -> dict[str, Any]:
        if not self._loaded:
            self.reload()
        return self._manifest

    def predict(self, candles: list[Candle], symbol: str, interval: str = "1h", persist: bool = False) -> dict[str, Any]:
        if not self.is_ready():
            return {
                "symbol": symbol,
                "interval": interval,
                "status": "model_not_ready",
                "message": "Trained ML model artifacts are not available yet. Run training pipeline via backend CLI or POST /models/retrain.",
                "models": {},
                "ensemble": None,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        if len(candles) < 55:
            return {
                "symbol": symbol,
                "interval": interval,
                "status": "insufficient_data",
                "message": f"At least 55 candles are needed to compute ML features (got {len(candles)}).",
                "models": {},
                "ensemble": None,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        df = candles_to_dataframe(candles)
        feats = build_feature_frame(df, interval=interval).dropna()
        if len(feats) < self._seq_len:
            return {
                "symbol": symbol,
                "interval": interval,
                "status": "insufficient_data",
                "message": "Not enough valid feature rows after indicator warmup.",
                "models": {},
                "ensemble": None,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        scaled = np.clip(self._scaler.transform(feats[FEATURE_COLUMNS].to_numpy(dtype=np.float32)), -8.0, 8.0)
        latest_row = scaled[-1:].copy()
        seq_window = scaled[-self._seq_len :][None, :, :]  # (1, seq_len, n_features)

        horizon_label = f"Next {self._horizon_bars} × {interval} bars"
        now_iso = datetime.now(timezone.utc).isoformat()
        model_outputs: dict[str, Any] = {}
        prob_vectors: list[np.ndarray] = []

        # 1. XGBoost
        if self._xgb_bundle:
            probs = self._xgb_bundle["model"].predict_proba(latest_row)[0]
            prob_vectors.append(probs)
            model_outputs["xgboost"] = {
                "name": "XGBoost",
                "version": self._xgb_bundle["version"],
                "prob_down": round(float(probs[0]), 4),
                "prob_sideways": round(float(probs[1]), 4),
                "prob_up": round(float(probs[2]), 4),
                "validation_metrics": self._xgb_bundle.get("metrics", {}),
            }

        # 2. LSTM (PyTorch)
        if self._lstm_model and self._lstm_bundle:
            with torch.no_grad():
                logits, pred_ret = self._lstm_model(torch.from_numpy(seq_window))
                probs = torch.softmax(logits, dim=-1).numpy()[0]
                exp_ret = float(pred_ret.numpy()[0])
            prob_vectors.append(probs)
            model_outputs["lstm"] = {
                "name": "LSTM Neural Net",
                "version": self._lstm_bundle["version"],
                "prob_down": round(float(probs[0]), 4),
                "prob_sideways": round(float(probs[1]), 4),
                "prob_up": round(float(probs[2]), 4),
                "expected_return_pct": round(exp_ret, 3),
                "validation_metrics": self._lstm_bundle.get("metrics", {}),
            }

        # 3. Random Forest
        if self._rf_bundle:
            probs = self._rf_bundle["model"].predict_proba(latest_row)[0]
            prob_vectors.append(probs)
            model_outputs["random_forest"] = {
                "name": "Random Forest",
                "version": self._rf_bundle["version"],
                "prob_down": round(float(probs[0]), 4),
                "prob_sideways": round(float(probs[1]), 4),
                "prob_up": round(float(probs[2]), 4),
                "validation_metrics": self._rf_bundle.get("metrics", {}),
            }

        avg = np.mean(prob_vectors, axis=0)
        dominant_idx = int(np.argmax(avg))
        dominant_label = {0: "DOWN", 1: "SIDEWAYS", 2: "UP"}[dominant_idx]

        # Model agreement check
        votes = [int(np.argmax(v)) for v in prob_vectors]
        agreement = round(votes.count(dominant_idx) / len(votes) * 100.0, 1)

        if persist:
            self._persist_predictions(symbol, interval, model_outputs, horizon_label)

        return {
            "symbol": symbol,
            "interval": interval,
            "status": "ready",
            "prediction_horizon": horizon_label,
            "horizon_bars": self._horizon_bars,
            "trained_at": self._manifest.get("trained_at"),
            "trained_on_symbols": self._manifest.get("symbols", []),
            "models": model_outputs,
            "ensemble": {
                "prob_down": round(float(avg[0]), 4),
                "prob_sideways": round(float(avg[1]), 4),
                "prob_up": round(float(avg[2]), 4),
                "dominant_direction": dominant_label,
                "model_agreement_pct": agreement,
            },
            "timestamp": now_iso,
            "disclaimer": "ML probabilities estimate historical pattern likelihood and never guarantee future returns.",
        }

    @staticmethod
    def _persist_predictions(symbol: str, interval: str, model_outputs: dict[str, Any], horizon_label: str) -> None:
        session = SessionLocal()
        try:
            for key, out in model_outputs.items():
                session.add(
                    ModelPrediction(
                        symbol=symbol,
                        interval=interval,
                        model_name=key,
                        model_version=out["version"],
                        prob_up=out["prob_up"],
                        prob_down=out["prob_down"],
                        prob_sideways=out["prob_sideways"],
                        expected_return_pct=out.get("expected_return_pct"),
                        horizon_label=horizon_label,
                    )
                )
            session.commit()
        except Exception:
            session.rollback()
        finally:
            session.close()


prediction_engine = PredictionEngine()
