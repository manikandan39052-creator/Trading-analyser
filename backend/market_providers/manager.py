"""Unified Market Data Manager — routing, caching, persistence, and health monitoring."""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from database.db import SessionLocal, cache
from database.models import MarketAsset, MarketCandle
from market_providers.base import (
    Candle,
    MarketDataProvider,
    MarketDataUnavailableError,
    Quote,
    get_market_status,
)
from market_providers.binance_provider import BinanceProvider
from market_providers.paid_providers import (
    AlpacaProvider,
    TwelveDataProvider,
    UpstoxProvider,
    ZerodhaKiteProvider,
)
from market_providers.yahoo_provider import YahooProvider

logger = logging.getLogger(__name__)


def asset_to_dict(a: MarketAsset) -> dict[str, Any]:
    return {
        "symbol": a.symbol,
        "display_name": a.display_name,
        "market": a.market,
        "exchange": a.exchange,
        "asset_type": a.asset_type,
        "currency": a.currency,
        "binance_symbol": a.binance_symbol,
        "yahoo_symbol": a.yahoo_symbol,
        "twelve_data_symbol": a.twelve_data_symbol,
        "alpaca_symbol": a.alpaca_symbol,
        "upstox_instrument_key": a.upstox_instrument_key,
        "kite_symbol": a.kite_symbol,
    }


# Common aliases users type in chat or search
SYMBOL_ALIASES = {
    "BTC": "BTCUSDT",
    "BITCOIN": "BTCUSDT",
    "BTC-USD": "BTCUSDT",
    "BTC/USD": "BTCUSDT",
    "ETH": "ETHUSDT",
    "ETHEREUM": "ETHUSDT",
    "ETH-USD": "ETHUSDT",
    "SOL": "SOLUSDT",
    "SOLANA": "SOLUSDT",
    "BNB": "BNBUSDT",
    "XRP": "XRPUSDT",
    "ADA": "ADAUSDT",
    "NIFTY": "NIFTY50",
    "NIFTY 50": "NIFTY50",
    "^NSEI": "NIFTY50",
    "BANKNIFTY": "BANKNIFTY",
    "BANK NIFTY": "BANKNIFTY",
    "^NSEBANK": "BANKNIFTY",
    "SENSEX": "SENSEX",
    "S&P 500": "SPX",
    "S&P500": "SPX",
    "SP500": "SPX",
    "NASDAQ": "IXIC",
    "USD/INR": "USDINR",
    "EUR/USD": "EURUSD",
    "GBP/USD": "GBPUSD",
    "USD/JPY": "USDJPY",
    "RELIANCE": "RELIANCE.NS",
    "TCS": "TCS.NS",
    "INFY": "INFY.NS",
    "INFOSYS": "INFY.NS",
    "HDFCBANK": "HDFCBANK.NS",
    "HDFC": "HDFCBANK.NS",
    "ICICIBANK": "ICICIBANK.NS",
    "TATAMOTORS": "TATAMOTORS.NS",
    "SBIN": "SBIN.NS",
    "SBI": "SBIN.NS",
}


class MarketDataManager:
    def __init__(self) -> None:
        self.upstox = UpstoxProvider()
        self.kite = ZerodhaKiteProvider()
        self.alpaca = AlpacaProvider()
        self.twelve_data = TwelveDataProvider()
        self.binance = BinanceProvider()
        self.yahoo = YahooProvider()
        self.providers: list[MarketDataProvider] = [
            self.binance,
            self.upstox,
            self.kite,
            self.alpaca,
            self.twelve_data,
            self.yahoo,
        ]

    def normalize_symbol(self, raw: str) -> str:
        s = raw.strip().upper()
        return SYMBOL_ALIASES.get(s, s)

    def get_asset(self, symbol: str, db: Optional[Session] = None) -> Optional[dict[str, Any]]:
        norm = self.normalize_symbol(symbol)
        own = db is None
        session = db or SessionLocal()
        try:
            row = session.query(MarketAsset).filter(MarketAsset.symbol == norm).first()
            return asset_to_dict(row) if row else None
        finally:
            if own:
                session.close()

    def list_assets(self, market: Optional[str] = None, query: Optional[str] = None, db: Optional[Session] = None) -> list[dict[str, Any]]:
        own = db is None
        session = db or SessionLocal()
        try:
            q = session.query(MarketAsset).filter(MarketAsset.is_active.is_(True))
            if market and market.upper() != "ALL":
                q = q.filter(MarketAsset.market == market.upper())
            rows = q.order_by(MarketAsset.market, MarketAsset.symbol).all()
            out = [asset_to_dict(r) for r in rows]
            if query:
                ql = query.strip().lower()
                out = [a for a in out if ql in a["symbol"].lower() or ql in a["display_name"].lower() or ql in a["exchange"].lower()]
            return out
        finally:
            if own:
                session.close()

    def _ordered_providers_for(self, asset: dict[str, Any]) -> list[MarketDataProvider]:
        m = asset["market"].upper()
        if m == "CRYPTO":
            order = [self.binance, self.twelve_data, self.yahoo]
        elif m == "INDIA":
            order = [self.upstox, self.kite, self.twelve_data, self.yahoo]
        elif m == "US":
            order = [self.alpaca, self.twelve_data, self.yahoo]
        elif m == "FOREX":
            order = [self.twelve_data, self.yahoo]
        else:
            order = [self.twelve_data, self.yahoo, self.binance]
        return [p for p in order if p.supports_asset(asset)]

    def supported_intervals_for(self, asset: dict[str, Any]) -> list[str]:
        intervals: list[str] = []
        for p in self._ordered_providers_for(asset):
            for iv in p.supported_intervals:
                if iv not in intervals:
                    intervals.append(iv)
        return intervals

    async def get_quote(self, symbol: str, force_refresh: bool = False) -> Quote:
        asset = self.get_asset(symbol)
        if not asset:
            raise MarketDataUnavailableError(f"Unknown symbol: {symbol}")

        cache_key = f"quote:{asset['symbol']}"
        if not force_refresh:
            cached = cache.get(cache_key)
            if cached:
                return Quote(**cached)

        errors: list[str] = []
        for provider in self._ordered_providers_for(asset):
            try:
                q = await provider.fetch_quote(asset)
                ttl = 10 if q.feed_type == "realtime" else 45
                cache.set(cache_key, q.to_dict(), ttl_seconds=ttl)
                return q
            except Exception as exc:
                errors.append(f"{provider.name}: {exc}")
                logger.warning("Quote provider %s failed for %s: %s", provider.name, asset["symbol"], exc)

        raise MarketDataUnavailableError(
            f"All market data providers failed for {asset['symbol']}. Details: {'; '.join(errors)}"
        )

    async def get_quotes_batch(self, symbols: list[str], concurrency: int = 8) -> dict[str, Quote]:
        sem = asyncio.Semaphore(concurrency)
        results: dict[str, Quote] = {}

        async def _one(sym: str) -> None:
            async with sem:
                try:
                    results[self.normalize_symbol(sym)] = await self.get_quote(sym)
                except Exception as exc:
                    logger.warning("Batch quote skipped %s: %s", sym, exc)

        await asyncio.gather(*[_one(s) for s in symbols])
        return results

    async def get_history(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 220,
        persist: bool = True,
    ) -> tuple[list[Candle], str, str]:
        """Return (candles, provider_name, feed_type). Persists valid candles to DB."""
        asset = self.get_asset(symbol)
        if not asset:
            raise MarketDataUnavailableError(f"Unknown symbol: {symbol}")

        cache_key = f"hist:{asset['symbol']}:{interval}:{limit}"
        cached = cache.get(cache_key)
        if cached:
            candles = [Candle(**c) for c in cached["candles"]]
            return candles, cached["provider"], cached["feed_type"]

        errors: list[str] = []
        for provider in self._ordered_providers_for(asset):
            if interval not in provider.supported_intervals:
                continue
            try:
                candles = await provider.fetch_history(asset, interval, limit=limit)
                if candles:
                    if persist:
                        self._persist_candles(asset["symbol"], interval, candles, provider.name, provider.feed_type)
                    ttl = 25 if interval in ("1m", "5m") else (90 if interval in ("15m", "30m", "1h") else 300)
                    cache.set(
                        cache_key,
                        {
                            "candles": [c.to_dict() for c in candles],
                            "provider": provider.name,
                            "feed_type": provider.feed_type,
                        },
                        ttl_seconds=ttl,
                    )
                    return candles, provider.name, provider.feed_type
            except Exception as exc:
                errors.append(f"{provider.name}: {exc}")
                logger.warning("History provider %s failed for %s (%s): %s", provider.name, asset["symbol"], interval, exc)

        # Fallback: serve previously stored verified candles from database (clearly marked cached)
        db_candles = self._load_candles_from_db(asset["symbol"], interval, limit)
        if db_candles:
            return db_candles, "database_cache", "cached"

        raise MarketDataUnavailableError(
            f"No historical OHLCV data available for {asset['symbol']} ({interval}). Errors: {'; '.join(errors)}"
        )

    def _persist_candles(self, symbol: str, interval: str, candles: list[Candle], provider: str, feed_type: str) -> None:
        """Persist validated OHLCV candles without duplicating existing bars."""
        session = SessionLocal()
        try:
            # Load recent timestamps to skip duplicates cleanly across SQLite & Postgres
            existing_ts = {
                row[0].replace(tzinfo=timezone.utc) if row[0].tzinfo is None else row[0]
                for row in session.query(MarketCandle.open_time)
                .filter(MarketCandle.symbol == symbol, MarketCandle.interval == interval)
                .all()
            }
            new_rows = []
            for c in candles:
                dt = datetime.fromtimestamp(c.open_time_ms / 1000, tz=timezone.utc)
                if dt in existing_ts:
                    continue
                new_rows.append(
                    MarketCandle(
                        symbol=symbol,
                        interval=interval,
                        open_time=dt,
                        open=c.open,
                        high=c.high,
                        low=c.low,
                        close=c.close,
                        volume=c.volume,
                        provider=provider,
                        feed_type=feed_type,
                    )
                )
            if new_rows:
                session.add_all(new_rows)
                session.commit()
        except Exception as exc:
            session.rollback()
            logger.debug("Candle persistence skipped: %s", exc)
        finally:
            session.close()

    def _load_candles_from_db(self, symbol: str, interval: str, limit: int) -> list[Candle]:
        session = SessionLocal()
        try:
            rows = (
                session.query(MarketCandle)
                .filter(MarketCandle.symbol == symbol, MarketCandle.interval == interval)
                .order_by(MarketCandle.open_time.desc())
                .limit(limit)
                .all()
            )
            rows.reverse()
            return [
                Candle(
                    timestamp=(r.open_time.replace(tzinfo=timezone.utc) if r.open_time.tzinfo is None else r.open_time).isoformat(),
                    open_time_ms=int((r.open_time.replace(tzinfo=timezone.utc) if r.open_time.tzinfo is None else r.open_time).timestamp() * 1000),
                    open=r.open,
                    high=r.high,
                    low=r.low,
                    close=r.close,
                    volume=r.volume,
                )
                for r in rows
            ]
        finally:
            session.close()

    def provider_statuses(self) -> list[dict[str, Any]]:
        return [p.health().to_dict() for p in self.providers]

    def market_hours_overview(self) -> dict[str, dict[str, Any]]:
        return {m: get_market_status(m) for m in ("INDIA", "US", "CRYPTO", "FOREX")}


market_manager = MarketDataManager()
