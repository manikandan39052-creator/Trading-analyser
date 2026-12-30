"""Binance Public Market Data provider (data-api.binance.vision) for live crypto data."""

import time
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from config import get_settings
from market_providers.base import (
    Candle,
    MarketDataProvider,
    MarketDataUnavailableError,
    ProviderHealth,
    Quote,
    clean_candles,
)

INTERVAL_MAP = {
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "1h": "1h",
    "4h": "4h",
    "1d": "1d",
    "1wk": "1w",
}


class BinanceProvider(MarketDataProvider):
    name = "binance_public"
    feed_type = "realtime"
    markets = ["CRYPTO"]
    supported_intervals = list(INTERVAL_MAP.keys())

    def __init__(self) -> None:
        self.settings = get_settings()
        self.base_url = self.settings.binance_base_url.rstrip("/")
        self._last_latency_ms: Optional[float] = None
        self._last_success_at: Optional[str] = None
        self._last_error: Optional[str] = None
        self._healthy: bool = True

    def is_configured(self) -> bool:
        return True

    def supports_asset(self, asset: dict[str, Any]) -> bool:
        return bool(asset.get("binance_symbol"))

    async def fetch_quote(self, asset: dict[str, Any]) -> Quote:
        sym = asset.get("binance_symbol")
        if not sym:
            raise MarketDataUnavailableError(f"Asset {asset['symbol']} has no Binance symbol")
        url = f"{self.base_url}/api/v3/ticker/24hr"
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, params={"symbol": sym})
                if resp.status_code == 429:
                    raise MarketDataUnavailableError("Binance rate limit exceeded (HTTP 429)")
                resp.raise_for_status()
                data = resp.json()
            self._last_latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            self._last_success_at = datetime.now(timezone.utc).isoformat()
            self._last_error = None
            self._healthy = True

            last_price = float(data["lastPrice"])
            prev_close = float(data.get("prevClosePrice") or data.get("openPrice") or last_price)
            change = float(data.get("priceChange") or (last_price - prev_close))
            change_pct = float(data.get("priceChangePercent") or 0.0)
            close_time = int(data.get("closeTime") or int(time.time() * 1000))
            ts = datetime.fromtimestamp(close_time / 1000, tz=timezone.utc).isoformat()
            return Quote(
                symbol=asset["symbol"],
                display_name=asset["display_name"],
                market=asset["market"],
                exchange="BINANCE",
                currency=asset["currency"],
                price=last_price,
                previous_close=prev_close,
                change=change,
                change_pct=change_pct,
                high_24h=float(data["highPrice"]) if data.get("highPrice") else None,
                low_24h=float(data["lowPrice"]) if data.get("lowPrice") else None,
                volume_24h=float(data["quoteVolume"]) if data.get("quoteVolume") else None,
                timestamp=ts,
                provider=self.name,
                feed_type="realtime",
                is_live=True,
                latency_note="Live public Binance market data feed",
                market_status="OPEN",
            )
        except Exception as exc:
            self._healthy = False
            self._last_error = str(exc)
            raise MarketDataUnavailableError(f"Binance quote failed for {sym}: {exc}") from exc

    async def fetch_history(self, asset: dict[str, Any], interval: str, limit: int = 200) -> list[Candle]:
        sym = asset.get("binance_symbol")
        if not sym:
            raise MarketDataUnavailableError(f"Asset {asset['symbol']} has no Binance symbol")
        bn_interval = INTERVAL_MAP.get(interval)
        if not bn_interval:
            raise MarketDataUnavailableError(f"Interval {interval} unsupported by Binance provider")
        limit = max(10, min(limit, 1000))
        url = f"{self.base_url}/api/v3/klines"
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url, params={"symbol": sym, "interval": bn_interval, "limit": limit})
                if resp.status_code == 429:
                    raise MarketDataUnavailableError("Binance rate limit exceeded (HTTP 429)")
                resp.raise_for_status()
                rows = resp.json()
            self._last_latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            self._last_success_at = datetime.now(timezone.utc).isoformat()
            self._last_error = None
            self._healthy = True

            candles = []
            for r in rows:
                open_ms = int(r[0])
                candles.append(
                    Candle(
                        timestamp=datetime.fromtimestamp(open_ms / 1000, tz=timezone.utc).isoformat(),
                        open_time_ms=open_ms,
                        open=float(r[1]),
                        high=float(r[2]),
                        low=float(r[3]),
                        close=float(r[4]),
                        volume=float(r[5]),
                    )
                )
            cleaned = clean_candles(candles)
            if not cleaned:
                raise MarketDataUnavailableError(f"Binance returned no valid candles for {sym}")
            return cleaned
        except Exception as exc:
            self._healthy = False
            self._last_error = str(exc)
            raise MarketDataUnavailableError(f"Binance history failed for {sym}: {exc}") from exc

    def health(self) -> ProviderHealth:
        return ProviderHealth(
            name=self.name,
            configured=True,
            healthy=self._healthy,
            feed_type=self.feed_type,
            markets=self.markets,
            supported_intervals=self.supported_intervals,
            last_latency_ms=self._last_latency_ms,
            last_success_at=self._last_success_at,
            last_error=self._last_error,
            notes="Public real-time cryptocurrency market data (no API key required).",
        )
