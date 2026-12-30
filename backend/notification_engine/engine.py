"""Notification and alert rule evaluation engine (with optional FCM dispatch)."""

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from config import get_settings
from database.db import SessionLocal
from database.models import AlertHistory
from websocket.manager import ws_manager

logger = logging.getLogger(__name__)


def fcm_configured() -> bool:
    import os

    path = get_settings().firebase_credentials_path
    return bool(path and os.path.exists(path))


async def evaluate_price_alerts(symbol: str, current_price: float) -> list[dict[str, Any]]:
    """Evaluate active price alerts for a symbol and trigger matching alerts."""
    session = SessionLocal()
    triggered: list[dict[str, Any]] = []
    try:
        rows = (
            session.query(AlertHistory)
            .filter(
                AlertHistory.symbol == symbol.upper(),
                AlertHistory.is_active.is_(True),
                AlertHistory.is_triggered.is_(False),
                AlertHistory.alert_type.in_(["PRICE_ABOVE", "PRICE_BELOW"]),
            )
            .all()
        )
        for row in rows:
            if row.target_value is None:
                continue
            hit = (row.alert_type == "PRICE_ABOVE" and current_price >= row.target_value) or (
                row.alert_type == "PRICE_BELOW" and current_price <= row.target_value
            )
            if hit:
                row.is_triggered = True
                row.triggered_at = datetime.now(timezone.utc)
                row.message = f"{row.symbol} hit {current_price:.4f} (target {row.alert_type.replace('_', ' ').lower()} {row.target_value:.4f})"
                triggered.append(
                    {
                        "id": row.id,
                        "symbol": row.symbol,
                        "alert_type": row.alert_type,
                        "message": row.message,
                        "triggered_at": row.triggered_at.isoformat(),
                    }
                )
        if triggered:
            session.commit()
            for item in triggered:
                await ws_manager.broadcast_alert(item)
    except Exception as exc:
        session.rollback()
        logger.debug("Alert evaluation error: %s", exc)
    finally:
        session.close()
    return triggered


def send_fcm_push(token: Optional[str], title: str, body: str) -> bool:
    """Placeholder-free FCM sender using firebase_admin when credentials are configured."""
    if not token or not fcm_configured():
        return False
    try:
        import firebase_admin  # type: ignore
        from firebase_admin import credentials, messaging  # type: ignore

        if not firebase_admin._apps:
            cred = credentials.Certificate(get_settings().firebase_credentials_path)
            firebase_admin.initialize_app(cred)
        msg = messaging.Message(
            notification=messaging.Notification(title=title, body=body),
            token=token,
        )
        messaging.send(msg)
        return True
    except Exception as exc:
        logger.warning("FCM push failed: %s", exc)
        return False
