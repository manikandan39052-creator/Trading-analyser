"""Database session management, initialization, and Redis-with-fallback cache."""

import json
import logging
import time
from threading import Lock
from typing import Any, Generator, Optional

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from config import get_settings
from database.models import Base, MarketAsset

logger = logging.getLogger(__name__)

settings = get_settings()

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    future=True,
)

if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Multi-market asset metadata catalog (NO prices are seeded here!)
SEED_ASSETS = [
    # Indian Stock Market (NSE / BSE)
    {"symbol": "NIFTY50", "display_name": "NIFTY 50", "market": "INDIA", "exchange": "NSE", "asset_type": "INDEX", "currency": "INR", "yahoo_symbol": "^NSEI", "twelve_data_symbol": "NIFTY", "upstox_instrument_key": "NSE_INDEX|Nifty 50", "kite_symbol": "NSE:NIFTY 50"},
    {"symbol": "BANKNIFTY", "display_name": "BANK NIFTY", "market": "INDIA", "exchange": "NSE", "asset_type": "INDEX", "currency": "INR", "yahoo_symbol": "^NSEBANK", "upstox_instrument_key": "NSE_INDEX|Nifty Bank", "kite_symbol": "NSE:NIFTY BANK"},
    {"symbol": "SENSEX", "display_name": "BSE SENSEX", "market": "INDIA", "exchange": "BSE", "asset_type": "INDEX", "currency": "INR", "yahoo_symbol": "^BSESN", "upstox_instrument_key": "BSE_INDEX|SENSEX", "kite_symbol": "BSE:SENSEX"},
    {"symbol": "RELIANCE.NS", "display_name": "Reliance Industries", "market": "INDIA", "exchange": "NSE", "asset_type": "STOCK", "currency": "INR", "yahoo_symbol": "RELIANCE.NS", "twelve_data_symbol": "RELIANCE:NSE", "kite_symbol": "NSE:RELIANCE"},
    {"symbol": "TCS.NS", "display_name": "Tata Consultancy Services", "market": "INDIA", "exchange": "NSE", "asset_type": "STOCK", "currency": "INR", "yahoo_symbol": "TCS.NS", "twelve_data_symbol": "TCS:NSE", "kite_symbol": "NSE:TCS"},
    {"symbol": "INFY.NS", "display_name": "Infosys Ltd", "market": "INDIA", "exchange": "NSE", "asset_type": "STOCK", "currency": "INR", "yahoo_symbol": "INFY.NS", "twelve_data_symbol": "INFY:NSE", "kite_symbol": "NSE:INFY"},
    {"symbol": "HDFCBANK.NS", "display_name": "HDFC Bank", "market": "INDIA", "exchange": "NSE", "asset_type": "STOCK", "currency": "INR", "yahoo_symbol": "HDFCBANK.NS", "twelve_data_symbol": "HDFCBANK:NSE", "kite_symbol": "NSE:HDFCBANK"},
    {"symbol": "ICICIBANK.NS", "display_name": "ICICI Bank", "market": "INDIA", "exchange": "NSE", "asset_type": "STOCK", "currency": "INR", "yahoo_symbol": "ICICIBANK.NS", "twelve_data_symbol": "ICICIBANK:NSE", "kite_symbol": "NSE:ICICIBANK"},
    {"symbol": "TATAMOTORS.NS", "display_name": "Tata Motors", "market": "INDIA", "exchange": "NSE", "asset_type": "STOCK", "currency": "INR", "yahoo_symbol": "TATAMOTORS.NS", "kite_symbol": "NSE:TATAMOTORS"},
    {"symbol": "SBIN.NS", "display_name": "State Bank of India", "market": "INDIA", "exchange": "NSE", "asset_type": "STOCK", "currency": "INR", "yahoo_symbol": "SBIN.NS", "kite_symbol": "NSE:SBIN"},
    # US Stock Market (NASDAQ / NYSE)
    {"symbol": "SPX", "display_name": "S&P 500", "market": "US", "exchange": "NYSE", "asset_type": "INDEX", "currency": "USD", "yahoo_symbol": "^GSPC", "twelve_data_symbol": "SPX"},
    {"symbol": "IXIC", "display_name": "NASDAQ Composite", "market": "US", "exchange": "NASDAQ", "asset_type": "INDEX", "currency": "USD", "yahoo_symbol": "^IXIC", "twelve_data_symbol": "IXIC"},
    {"symbol": "AAPL", "display_name": "Apple Inc.", "market": "US", "exchange": "NASDAQ", "asset_type": "STOCK", "currency": "USD", "yahoo_symbol": "AAPL", "twelve_data_symbol": "AAPL", "alpaca_symbol": "AAPL"},
    {"symbol": "NVDA", "display_name": "NVIDIA Corp.", "market": "US", "exchange": "NASDAQ", "asset_type": "STOCK", "currency": "USD", "yahoo_symbol": "NVDA", "twelve_data_symbol": "NVDA", "alpaca_symbol": "NVDA"},
    {"symbol": "MSFT", "display_name": "Microsoft Corp.", "market": "US", "exchange": "NASDAQ", "asset_type": "STOCK", "currency": "USD", "yahoo_symbol": "MSFT", "twelve_data_symbol": "MSFT", "alpaca_symbol": "MSFT"},
    {"symbol": "TSLA", "display_name": "Tesla Inc.", "market": "US", "exchange": "NASDAQ", "asset_type": "STOCK", "currency": "USD", "yahoo_symbol": "TSLA", "twelve_data_symbol": "TSLA", "alpaca_symbol": "TSLA"},
    {"symbol": "GOOGL", "display_name": "Alphabet Inc.", "market": "US", "exchange": "NASDAQ", "asset_type": "STOCK", "currency": "USD", "yahoo_symbol": "GOOGL", "twelve_data_symbol": "GOOGL", "alpaca_symbol": "GOOGL"},
    {"symbol": "AMZN", "display_name": "Amazon.com Inc.", "market": "US", "exchange": "NASDAQ", "asset_type": "STOCK", "currency": "USD", "yahoo_symbol": "AMZN", "twelve_data_symbol": "AMZN", "alpaca_symbol": "AMZN"},
    # Cryptocurrency (Binance public vision + Yahoo fallback)
    {"symbol": "BTCUSDT", "display_name": "Bitcoin", "market": "CRYPTO", "exchange": "BINANCE", "asset_type": "CRYPTO", "currency": "USD", "binance_symbol": "BTCUSDT", "yahoo_symbol": "BTC-USD", "twelve_data_symbol": "BTC/USD"},
    {"symbol": "ETHUSDT", "display_name": "Ethereum", "market": "CRYPTO", "exchange": "BINANCE", "asset_type": "CRYPTO", "currency": "USD", "binance_symbol": "ETHUSDT", "yahoo_symbol": "ETH-USD", "twelve_data_symbol": "ETH/USD"},
    {"symbol": "SOLUSDT", "display_name": "Solana", "market": "CRYPTO", "exchange": "BINANCE", "asset_type": "CRYPTO", "currency": "USD", "binance_symbol": "SOLUSDT", "yahoo_symbol": "SOL-USD", "twelve_data_symbol": "SOL/USD"},
    {"symbol": "BNBUSDT", "display_name": "BNB", "market": "CRYPTO", "exchange": "BINANCE", "asset_type": "CRYPTO", "currency": "USD", "binance_symbol": "BNBUSDT", "yahoo_symbol": "BNB-USD", "twelve_data_symbol": "BNB/USD"},
    {"symbol": "XRPUSDT", "display_name": "XRP", "market": "CRYPTO", "exchange": "BINANCE", "asset_type": "CRYPTO", "currency": "USD", "binance_symbol": "XRPUSDT", "yahoo_symbol": "XRP-USD", "twelve_data_symbol": "XRP/USD"},
    {"symbol": "ADAUSDT", "display_name": "Cardano", "market": "CRYPTO", "exchange": "BINANCE", "asset_type": "CRYPTO", "currency": "USD", "binance_symbol": "ADAUSDT", "yahoo_symbol": "ADA-USD", "twelve_data_symbol": "ADA/USD"},
    # Forex
    {"symbol": "USDINR", "display_name": "USD / INR", "market": "FOREX", "exchange": "FX", "asset_type": "FOREX", "currency": "INR", "yahoo_symbol": "USDINR=X", "twelve_data_symbol": "USD/INR"},
    {"symbol": "EURUSD", "display_name": "EUR / USD", "market": "FOREX", "exchange": "FX", "asset_type": "FOREX", "currency": "USD", "yahoo_symbol": "EURUSD=X", "twelve_data_symbol": "EUR/USD"},
    {"symbol": "GBPUSD", "display_name": "GBP / USD", "market": "FOREX", "exchange": "FX", "asset_type": "FOREX", "currency": "USD", "yahoo_symbol": "GBPUSD=X", "twelve_data_symbol": "GBP/USD"},
    {"symbol": "USDJPY", "display_name": "USD / JPY", "market": "FOREX", "exchange": "FX", "asset_type": "FOREX", "currency": "JPY", "yahoo_symbol": "USDJPY=X", "twelve_data_symbol": "USD/JPY"},
]


def init_db() -> None:
    """Create all tables and seed market asset definitions."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        existing = {row[0] for row in db.query(MarketAsset.symbol).all()}
        for asset in SEED_ASSETS:
            if asset["symbol"] not in existing:
                db.add(MarketAsset(**asset))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


class CacheBackend:
    """Redis cache with transparent thread-safe in-memory TTL fallback."""

    def __init__(self) -> None:
        self._redis = None
        self._memory: dict[str, tuple[float, str]] = {}
        self._lock = Lock()
        self.backend_name = "memory"
        if settings.redis_url:
            try:
                import redis  # type: ignore

                client = redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
                client.ping()
                self._redis = client
                self.backend_name = "redis"
                logger.info("Connected to Redis cache at %s", settings.redis_url)
            except Exception as exc:
                logger.warning("Redis unavailable (%s); using in-memory TTL cache.", exc)

    def get(self, key: str) -> Optional[Any]:
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
                return json.loads(raw) if raw is not None else None
            except Exception:
                pass
        with self._lock:
            item = self._memory.get(key)
            if item is None:
                return None
            exp, raw = item
            if exp < time.time():
                self._memory.pop(key, None)
                return None
            return json.loads(raw)

    def set(self, key: str, value: Any, ttl_seconds: int = 30) -> None:
        raw = json.dumps(value, default=str)
        if self._redis is not None:
            try:
                self._redis.setex(key, ttl_seconds, raw)
                return
            except Exception:
                pass
        with self._lock:
            # Simple size bound to prevent unbounded memory growth
            if len(self._memory) > 2000:
                now = time.time()
                expired = [k for k, (e, _) in self._memory.items() if e < now]
                for k in expired:
                    self._memory.pop(k, None)
            self._memory[key] = (time.time() + ttl_seconds, raw)

    def delete(self, key: str) -> None:
        if self._redis is not None:
            try:
                self._redis.delete(key)
            except Exception:
                pass
        with self._lock:
            self._memory.pop(key, None)

    def status(self) -> dict[str, Any]:
        return {
            "backend": self.backend_name,
            "connected": True,
            "redis_configured": bool(settings.redis_url),
        }


cache = CacheBackend()
