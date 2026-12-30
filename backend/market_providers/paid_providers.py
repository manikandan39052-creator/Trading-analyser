"""Configurable institutional/broker market data provider adapters.

Each adapter activates automatically when its API credentials are supplied via backend .env.
Credentials are NEVER exposed to Android clients.
"""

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
    get_market_status,
)


class TwelveDataProvider(MarketDataProvider):
    name = "twelve_data"
    feed_type = "realtime"
    markets = ["INDIA", "US", "FOREX", "CRYPTO"]
    supported_intervals = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1wk"]
    BASE_URL = "https://api.twelvedata.com"

    def __init__(self) -> None:
        self.settings = get_settings()
        self._last_latency_ms: Optional[float] = None
        self._last_success_at: Optional[str] = None
        self._last_error: Optional[str] = None

    def is_configured(self) -> bool:
        return bool(self.settings.twelve_data_api_key)

    def supports_asset(self, asset: dict[str, Any]) -> bool:
        return self.is_configured() and bool(asset.get("twelve_data_symbol"))

    async def fetch_quote(self, asset: dict[str, Any]) -> Quote:
        if not self.is_configured():
            raise MarketDataUnavailableError("Twelve Data API key not configured")
        sym = asset.get("twelve_data_symbol")
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{self.BASE_URL}/quote", params={"symbol": sym, "apikey": self.settings.twelve_data_api_key})
            resp.raise_for_status()
            d = resp.json()
        if d.get("status") == "error":
            self._last_error = d.get("message", "Unknown Twelve Data error")
            raise MarketDataUnavailableError(self._last_error)
        self._last_latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        self._last_success_at = datetime.now(timezone.utc).isoformat()
        self._last_error = None
        price = float(d["close"])
        prev = float(d.get("previous_close") or price)
        return Quote(
            symbol=asset["symbol"],
            display_name=asset["display_name"],
            market=asset["market"],
            exchange=d.get("exchange") or asset["exchange"],
            currency=d.get("currency") or asset["currency"],
            price=price,
            previous_close=prev,
            change=float(d.get("change") or (price - prev)),
            change_pct=float(d.get("percent_change") or 0.0),
            high_24h=float(d["high"]) if d.get("high") else None,
            low_24h=float(d["low"]) if d.get("low") else None,
            volume_24h=float(d["volume"]) if d.get("volume") else None,
            timestamp=datetime.now(timezone.utc).isoformat(),
            provider=self.name,
            feed_type="realtime",
            is_live=True,
            latency_note="Twelve Data API feed",
            market_status=get_market_status(asset["market"])["status"],
        )

    async def fetch_history(self, asset: dict[str, Any], interval: str, limit: int = 200) -> list[Candle]:
        if not self.is_configured():
            raise MarketDataUnavailableError("Twelve Data API key not configured")
        sym = asset.get("twelve_data_symbol")
        iv_map = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h", "4h": "4h", "1d": "1day", "1wk": "1week"}
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{self.BASE_URL}/time_series",
                params={"symbol": sym, "interval": iv_map.get(interval, "1h"), "outputsize": min(limit, 500), "apikey": self.settings.twelve_data_api_key},
            )
            resp.raise_for_status()
            d = resp.json()
        if d.get("status") == "error" or "values" not in d:
            raise MarketDataUnavailableError(d.get("message", "Twelve Data returned no values"))
        candles = []
        for row in reversed(d["values"]):
            dt = datetime.fromisoformat(row["datetime"].replace(" ", "T")).replace(tzinfo=timezone.utc)
            candles.append(
                Candle(
                    timestamp=dt.isoformat(),
                    open_time_ms=int(dt.timestamp() * 1000),
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    volume=float(row.get("volume") or 0.0),
                )
            )
        return clean_candles(candles)

    def health(self) -> ProviderHealth:
        return ProviderHealth(
            name=self.name,
            configured=self.is_configured(),
            healthy=self.is_configured() and self._last_error is None,
            feed_type=self.feed_type,
            markets=self.markets,
            supported_intervals=self.supported_intervals,
            last_latency_ms=self._last_latency_ms,
            last_success_at=self._last_success_at,
            last_error=self._last_error,
            notes="Set TWELVE_DATA_API_KEY in backend/.env to enable real-time FX, US, and India quotes.",
        )


class AlpacaProvider(MarketDataProvider):
    name = "alpaca"
    feed_type = "realtime"
    markets = ["US"]
    supported_intervals = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1wk"]
    DATA_URL = "https://data.alpaca.markets/v2"

    def __init__(self) -> None:
        self.settings = get_settings()
        self._last_error: Optional[str] = None

    def is_configured(self) -> bool:
        return bool(self.settings.alpaca_api_key and self.settings.alpaca_secret_key)

    def supports_asset(self, asset: dict[str, Any]) -> bool:
        return self.is_configured() and bool(asset.get("alpaca_symbol"))

    def _headers(self) -> dict[str, str]:
        return {
            "APCA-API-KEY-ID": self.settings.alpaca_api_key,
            "APCA-API-SECRET-KEY": self.settings.alpaca_secret_key,
        }

    async def fetch_quote(self, asset: dict[str, Any]) -> Quote:
        if not self.is_configured():
            raise MarketDataUnavailableError("Alpaca credentials not configured")
        sym = asset["alpaca_symbol"]
        async with httpx.AsyncClient(timeout=8.0, headers=self._headers()) as client:
            resp = await client.get(f"{self.DATA_URL}/stocks/{sym}/snapshot")
            resp.raise_for_status()
            d = resp.json()
        trade = d.get("latestTrade") or {}
        daily = d.get("dailyBar") or {}
        prev = d.get("prevDailyBar") or {}
        price = float(trade.get("p") or daily.get("c") or 0.0)
        prev_c = float(prev.get("c") or price)
        change = price - prev_c
        return Quote(
            symbol=asset["symbol"],
            display_name=asset["display_name"],
            market="US",
            exchange=asset["exchange"],
            currency="USD",
            price=price,
            previous_close=prev_c,
            change=change,
            change_pct=(change / prev_c * 100.0) if prev_c else 0.0,
            high_24h=float(daily["h"]) if daily.get("h") else None,
            low_24h=float(daily["l"]) if daily.get("l") else None,
            volume_24h=float(daily["v"]) if daily.get("v") else None,
            timestamp=trade.get("t") or datetime.now(timezone.utc).isoformat(),
            provider=self.name,
            feed_type="realtime",
            is_live=True,
            latency_note="Alpaca US Equities IEX/SIP feed",
            market_status=get_market_status("US")["status"],
        )

    async def fetch_history(self, asset: dict[str, Any], interval: str, limit: int = 200) -> list[Candle]:
        if not self.is_configured():
            raise MarketDataUnavailableError("Alpaca credentials not configured")
        sym = asset["alpaca_symbol"]
        tf_map = {"1m": "1Min", "5m": "5Min", "15m": "15Min", "30m": "30Min", "1h": "1Hour", "4h": "4Hour", "1d": "1Day", "1wk": "1Week"}
        async with httpx.AsyncClient(timeout=10.0, headers=self._headers()) as client:
            resp = await client.get(
                f"{self.DATA_URL}/stocks/{sym}/bars",
                params={"timeframe": tf_map.get(interval, "1Hour"), "limit": min(limit, 500)},
            )
            resp.raise_for_status()
            bars = resp.json().get("bars") or []
        candles = []
        for b in bars:
            dt = datetime.fromisoformat(b["t"].replace("Z", "+00:00"))
            candles.append(
                Candle(
                    timestamp=dt.isoformat(),
                    open_time_ms=int(dt.timestamp() * 1000),
                    open=float(b["o"]),
                    high=float(b["h"]),
                    low=float(b["l"]),
                    close=float(b["c"]),
                    volume=float(b.get("v") or 0.0),
                )
            )
        return clean_candles(candles)

    def health(self) -> ProviderHealth:
        return ProviderHealth(
            name=self.name,
            configured=self.is_configured(),
            healthy=self.is_configured() and self._last_error is None,
            feed_type=self.feed_type,
            markets=self.markets,
            supported_intervals=self.supported_intervals,
            last_error=self._last_error,
            notes="Set ALPACA_API_KEY and ALPACA_SECRET_KEY in backend/.env for real-time US stock feeds.",
        )


class UpstoxProvider(MarketDataProvider):
    name = "upstox"
    feed_type = "realtime"
    markets = ["INDIA"]
    supported_intervals = ["1m", "30m", "1d", "1wk"]
    BASE_URL = "https://api.upstox.com/v2"

    def __init__(self) -> None:
        self.settings = get_settings()
        self._last_error: Optional[str] = None

    def is_configured(self) -> bool:
        return bool(self.settings.upstox_access_token)

    def supports_asset(self, asset: dict[str, Any]) -> bool:
        return self.is_configured() and bool(asset.get("upstox_instrument_key"))

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.settings.upstox_access_token}", "Accept": "application/json"}

    async def fetch_quote(self, asset: dict[str, Any]) -> Quote:
        if not self.is_configured():
            raise MarketDataUnavailableError("Upstox access token not configured")
        key = asset["upstox_instrument_key"]
        async with httpx.AsyncClient(timeout=8.0, headers=self._headers()) as client:
            resp = await client.get(f"{self.BASE_URL}/market-quote/quotes", params={"instrument_key": key})
            resp.raise_for_status()
            data = resp.json().get("data", {})
        if not data:
            raise MarketDataUnavailableError(f"Upstox returned empty quote for {key}")
        q = next(iter(data.values()))
        price = float(q["last_price"])
        ohlc = q.get("ohlc") or {}
        prev = float(ohlc.get("close") or price)
        change = float(q.get("net_change") or (price - prev))
        return Quote(
            symbol=asset["symbol"],
            display_name=asset["display_name"],
            market="INDIA",
            exchange=asset["exchange"],
            currency="INR",
            price=price,
            previous_close=prev,
            change=change,
            change_pct=(change / prev * 100.0) if prev else 0.0,
            high_24h=float(ohlc["high"]) if ohlc.get("high") else None,
            low_24h=float(ohlc["low"]) if ohlc.get("low") else None,
            volume_24h=float(q["volume"]) if q.get("volume") else None,
            timestamp=datetime.now(timezone.utc).isoformat(),
            provider=self.name,
            feed_type="realtime",
            is_live=True,
            latency_note="Upstox NSE/BSE broker feed",
            market_status=get_market_status("INDIA")["status"],
        )

    async def fetch_history(self, asset: dict[str, Any], interval: str, limit: int = 200) -> list[Candle]:
        raise MarketDataUnavailableError("Upstox historical intraday requires date-range query; falling back to secondary provider.")

    def health(self) -> ProviderHealth:
        return ProviderHealth(
            name=self.name,
            configured=self.is_configured(),
            healthy=self.is_configured() and self._last_error is None,
            feed_type=self.feed_type,
            markets=self.markets,
            supported_intervals=self.supported_intervals,
            last_error=self._last_error,
            notes="Set UPSTOX_ACCESS_TOKEN in backend/.env for live NSE/BSE broker feeds.",
        )


class ZerodhaKiteProvider(MarketDataProvider):
    name = "zerodha_kite"
    feed_type = "realtime"
    markets = ["INDIA"]
    supported_intervals = ["1m", "5m", "15m", "30m", "1h", "1d"]
    BASE_URL = "https://api.kite.trade"

    def __init__(self) -> None:
        self.settings = get_settings()
        self._last_error: Optional[str] = None

    def is_configured(self) -> bool:
        return bool(self.settings.kite_api_key and self.settings.kite_access_token)

    def supports_asset(self, asset: dict[str, Any]) -> bool:
        return self.is_configured() and bool(asset.get("kite_symbol"))

    def _headers(self) -> dict[str, str]:
        return {
            "X-Kite-Version": "3",
            "Authorization": f"token {self.settings.kite_api_key}:{self.settings.kite_access_token}",
        }

    async def fetch_quote(self, asset: dict[str, Any]) -> Quote:
        if not self.is_configured():
            raise MarketDataUnavailableError("Zerodha Kite credentials not configured")
        ksym = asset["kite_symbol"]
        async with httpx.AsyncClient(timeout=8.0, headers=self._headers()) as client:
            resp = await client.get(f"{self.BASE_URL}/quote", params={"i": ksym})
            resp.raise_for_status()
            data = resp.json().get("data", {})
        q = data.get(ksym)
        if not q:
            raise MarketDataUnavailableError(f"Kite returned empty quote for {ksym}")
        price = float(q["last_price"])
        ohlc = q.get("ohlc") or {}
        prev = float(ohlc.get("close") or price)
        change = price - prev
        return Quote(
            symbol=asset["symbol"],
            display_name=asset["display_name"],
            market="INDIA",
            exchange=asset["exchange"],
            currency="INR",
            price=price,
            previous_close=prev,
            change=change,
            change_pct=(change / prev * 100.0) if prev else 0.0,
            high_24h=float(ohlc["high"]) if ohlc.get("high") else None,
            low_24h=float(ohlc["low"]) if ohlc.get("low") else None,
            volume_24h=float(q["volume"]) if q.get("volume") else None,
            timestamp=datetime.now(timezone.utc).isoformat(),
            provider=self.name,
            feed_type="realtime",
            is_live=True,
            latency_note="Zerodha Kite Connect NSE/BSE feed",
            market_status=get_market_status("INDIA")["status"],
        )

    async def fetch_history(self, asset: dict[str, Any], interval: str, limit: int = 200) -> list[Candle]:
        raise MarketDataUnavailableError("Kite historical API requires instrument_token mapping; falling back.")

    def health(self) -> ProviderHealth:
        return ProviderHealth(
            name=self.name,
            configured=self.is_configured(),
            healthy=self.is_configured() and self._last_error is None,
            feed_type=self.feed_type,
            markets=self.markets,
            supported_intervals=self.supported_intervals,
            last_error=self._last_error,
            notes="Set KITE_API_KEY and KITE_ACCESS_TOKEN in backend/.env for live Zerodha Kite Connect data.",
        )
