"""WebSocket connection manager for live market updates and alerts."""

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        self.market_clients: dict[WebSocket, set[str]] = {}
        self.alert_clients: set[WebSocket] = set()

    async def connect_market(self, ws: WebSocket, symbols: set[str] | None = None) -> None:
        await ws.accept()
        self.market_clients[ws] = {s.upper() for s in (symbols or set())}

    def update_subscriptions(self, ws: WebSocket, symbols: set[str]) -> None:
        if ws in self.market_clients:
            self.market_clients[ws] = {s.upper() for s in symbols}

    def disconnect_market(self, ws: WebSocket) -> None:
        self.market_clients.pop(ws, None)

    async def connect_alerts(self, ws: WebSocket) -> None:
        await ws.accept()
        self.alert_clients.add(ws)

    def disconnect_alerts(self, ws: WebSocket) -> None:
        self.alert_clients.discard(ws)

    async def broadcast_quote(self, quote_dict: dict[str, Any]) -> None:
        if not self.market_clients:
            return
        sym = str(quote_dict.get("symbol", "")).upper()
        payload = json.dumps({"type": "quote", "data": quote_dict})
        dead: list[WebSocket] = []
        for ws, subs in list(self.market_clients.items()):
            if subs and sym not in subs:
                continue
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect_market(ws)

    async def broadcast_alert(self, alert_dict: dict[str, Any]) -> None:
        if not self.alert_clients:
            return
        payload = json.dumps({"type": "alert", "data": alert_dict})
        dead: list[WebSocket] = []
        for ws in list(self.alert_clients):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect_alerts(ws)


ws_manager = ConnectionManager()


async def market_broadcast_loop(stop_event: asyncio.Event) -> None:
    """Periodically broadcast real-time quotes to connected WebSocket clients."""
    from market_providers.manager import market_manager

    while not stop_event.is_set():
        try:
            if ws_manager.market_clients:
                syms: set[str] = set()
                for subs in ws_manager.market_clients.values():
                    syms.update(subs or {"BTCUSDT", "ETHUSDT", "SOLUSDT", "NIFTY50", "SPX", "USDINR"})
                quotes = await market_manager.get_quotes_batch(list(syms)[:12])
                for q in quotes.values():
                    await ws_manager.broadcast_quote(q.to_dict())
        except Exception as exc:
            logger.debug("WS broadcast cycle error: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=12.0)
        except asyncio.TimeoutError:
            continue
