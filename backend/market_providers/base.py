"""Base abstractions, data validation, and trading hours utilities for market providers."""

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo


SUPPORTED_INTERVALS = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1wk"]


class MarketDataUnavailableError(RuntimeError):
    """Raised when no configured/healthy provider can return verified market data."""


@dataclass
class Quote:
    symbol: str
    display_name: str
    market: str
    exchange: str
    currency: str
    price: float
    previous_close: Optional[float]
    change: float
    change_pct: float
    high_24h: Optional[float]
    low_24h: Optional[float]
    volume_24h: Optional[float]
    timestamp: str  # ISO 8601 UTC
    provider: str
    feed_type: str  # "realtime" | "delayed" | "cached"
    is_live: bool
    latency_note: str
    market_status: str = "OPEN"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Candle:
    timestamp: str  # ISO 8601 UTC
    open_time_ms: int
    open: float
    high: float
    low: float
    close: float
    volume: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProviderHealth:
    name: str
    configured: bool
    healthy: bool
    feed_type: str
    markets: list[str]
    supported_intervals: list[str]
    last_latency_ms: Optional[float] = None
    last_success_at: Optional[str] = None
    last_error: Optional[str] = None
    notes: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_candle(c: Candle) -> bool:
    """Validate OHLCV candle integrity — reject invalid or corrupted market rows."""
    if c.open <= 0 or c.high <= 0 or c.low <= 0 or c.close <= 0:
        return False
    if c.high < max(c.open, c.close) - 1e-6:
        return False
    if c.low > min(c.open, c.close) + 1e-6:
        return False
    if c.high < c.low:
        return False
    if c.volume < 0:
        return False
    return True


def clean_candles(candles: list[Candle]) -> list[Candle]:
    """Deduplicate by timestamp, sort chronologically, and validate OHLCV consistency."""
    by_ts: dict[int, Candle] = {}
    for c in candles:
        if validate_candle(c):
            by_ts[c.open_time_ms] = c
    return [by_ts[k] for k in sorted(by_ts.keys())]


def get_market_status(market: str, now_utc: Optional[datetime] = None) -> dict[str, Any]:
    """Compute realistic market-specific trading hours status."""
    now = now_utc or datetime.now(timezone.utc)
    m = market.upper()
    if m == "CRYPTO":
        return {"market": "CRYPTO", "status": "OPEN", "session": "24/7 Continuous", "timezone": "UTC"}
    if m == "FOREX":
        wd = now.weekday()  # Mon=0 .. Sun=6
        hr = now.hour
        is_open = not (wd == 5 or (wd == 4 and hr >= 22) or (wd == 6 and hr < 22))
        return {
            "market": "FOREX",
            "status": "OPEN" if is_open else "CLOSED",
            "session": "Global FX (Sun 22:00 – Fri 22:00 UTC)",
            "timezone": "UTC",
        }
    if m == "INDIA":
        ist = now.astimezone(ZoneInfo("Asia/Kolkata"))
        if ist.weekday() >= 5:
            return {"market": "INDIA", "status": "CLOSED", "session": "Weekend (NSE/BSE Closed)", "timezone": "IST"}
        t = ist.time()
        if time(9, 0) <= t < time(9, 15):
            return {"market": "INDIA", "status": "PRE_MARKET", "session": "Pre-Open (09:00–09:15 IST)", "timezone": "IST"}
        if time(9, 15) <= t <= time(15, 30):
            return {"market": "INDIA", "status": "OPEN", "session": "Regular (09:15–15:30 IST)", "timezone": "IST"}
        return {"market": "INDIA", "status": "CLOSED", "session": "Closed (Opens 09:15 IST)", "timezone": "IST"}
    if m == "US":
        et = now.astimezone(ZoneInfo("America/New_York"))
        if et.weekday() >= 5:
            return {"market": "US", "status": "CLOSED", "session": "Weekend (NYSE/NASDAQ Closed)", "timezone": "ET"}
        t = et.time()
        if time(4, 0) <= t < time(9, 30):
            return {"market": "US", "status": "PRE_MARKET", "session": "Pre-Market (04:00–09:30 ET)", "timezone": "ET"}
        if time(9, 30) <= t <= time(16, 0):
            return {"market": "US", "status": "OPEN", "session": "Regular (09:30–16:00 ET)", "timezone": "ET"}
        if time(16, 0) < t <= time(20, 0):
            return {"market": "US", "status": "AFTER_HOURS", "session": "After-Hours (16:00–20:00 ET)", "timezone": "ET"}
        return {"market": "US", "status": "CLOSED", "session": "Closed (Opens 09:30 ET)", "timezone": "ET"}
    return {"market": m, "status": "UNKNOWN", "session": "Unknown", "timezone": "UTC"}


class MarketDataProvider(ABC):
    """Abstract interface implemented by all market data providers."""

    name: str
    feed_type: str
    markets: list[str]
    supported_intervals: list[str]

    @abstractmethod
    def is_configured(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def supports_asset(self, asset: dict[str, Any]) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def fetch_quote(self, asset: dict[str, Any]) -> Quote:
        raise NotImplementedError

    @abstractmethod
    async def fetch_history(self, asset: dict[str, Any], interval: str, limit: int = 200) -> list[Candle]:
        raise NotImplementedError

    @abstractmethod
    def health(self) -> ProviderHealth:
        raise NotImplementedError
