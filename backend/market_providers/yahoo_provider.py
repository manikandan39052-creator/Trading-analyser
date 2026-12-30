"""Yahoo Finance public chart API provider (delayed exchange feeds; clearly labeled)."""

import time
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from market_providers.base import (
    Candle,
    MarketDataProvider,
    MarketDataUnavailableError,
    ProviderHealth,
    Quote,
    clean_candles,
    get_market_status,
)

# Yahoo Finance chart API interval -> sensible max range to ensure enough bars
INTERVAL_RANGE_MAP = {
    "1m": ("1m", "5d"),
    "5m": ("5m", "1mo"),
    "15m": ("15m", "1mo"),
    "30m": ("30m", "1mo"),
    "1h": ("60m", "3mo"),
    "4h": ("60m", "6mo"),  # aggregated into 4h bars locally
    "1d": ("1d", "2y"),
    "1wk": ("1wk", "5y"),
}


class YahooProvider(MarketDataProvider):
    name = "yahoo_public"
    feed_type = "delayed"
    markets = ["INDIA", "US", "FOREX", "CRYPTO"]
    supported_intervals = list(INTERVAL_RANGE_MAP.keys())

    BASE_URL = "https://query1.finance.yahoo.com/v8/finance/chart"
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (TradeMindAI/1.0; +https://github.com/manikandan39052-creator/Trading-analyser)"
    }

    def __init__(self) -> None:
        self._last_latency_ms: Optional[float] = None
        self._last_success_at: Optional[str] = None
        self._last_error: Optional[str] = None
        self._healthy: bool = True

    def is_configured(self) -> bool:
        return True

    def supports_asset(self, asset: dict[str, Any]) -> bool:
        return bool(asset.get("yahoo_symbol"))

    async def _fetch_chart(self, yahoo_symbol: str, interval: str, range_str: str) -> dict[str, Any]:
        url = f"{self.BASE_URL}/{yahoo_symbol}"
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=10.0, headers=self.HEADERS) as client:
            resp = await client.get(url, params={"interval": interval, "range": range_str, "includePrePost": "false"})
            if resp.status_code == 429:
                raise MarketDataUnavailableError("Yahoo Finance rate limit hit (HTTP 429)")
            resp.raise_for_status()
            payload = resp.json()
        self._last_latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        self._last_success_at = datetime.now(timezone.utc).isoformat()
        self._last_error = None
        self._healthy = True

        result = payload.get("chart", {}).get("result")
        if not result:
            err = payload.get("chart", {}).get("error")
            raise MarketDataUnavailableError(f"Yahoo returned empty result for {yahoo_symbol}: {err}")
        return result[0]

    async def fetch_quote(self, asset: dict[str, Any]) -> Quote:
        ysym = asset.get("yahoo_symbol")
        if not ysym:
            raise MarketDataUnavailableError(f"Asset {asset['symbol']} has no Yahoo symbol")
        try:
            chart = await self._fetch_chart(ysym, "1d", "5d")
            meta = chart.get("meta", {})
            price = meta.get("regularMarketPrice")
            if price is None:
                closes = chart.get("indicators", {}).get("quote", [{}])[0].get("close", [])
                valid_closes = [c for c in closes if c is not None]
                if not valid_closes:
                    raise MarketDataUnavailableError(f"No valid price for {ysym}")
                price = valid_closes[-1]
            price = float(price)

            prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")
            if prev_close is None:
                closes = [c for c in chart.get("indicators", {}).get("quote", [{}])[0].get("close", []) if c is not None]
                prev_close = float(closes[-2]) if len(closes) >= 2 else price
            else:
                prev_close = float(prev_close)

            change = price - prev_close
            change_pct = (change / prev_close * 100.0) if prev_close else 0.0
            ts_unix = meta.get("regularMarketTime") or int(time.time())
            ts = datetime.fromtimestamp(int(ts_unix), tz=timezone.utc).isoformat()
            status_info = get_market_status(asset["market"])
            feed = "delayed" if asset["market"] in ("INDIA", "US") else "delayed"
            note = (
                "Public delayed exchange feed (configure Upstox/Kite/Alpaca/Twelve Data for broker real-time)"
                if asset["market"] in ("INDIA", "US")
                else "Public indicative market feed"
            )
            return Quote(
                symbol=asset["symbol"],
                display_name=asset["display_name"],
                market=asset["market"],
                exchange=asset["exchange"],
                currency=meta.get("currency") or asset["currency"],
                price=price,
                previous_close=prev_close,
                change=change,
                change_pct=change_pct,
                high_24h=float(meta["regularMarketDayHigh"]) if meta.get("regularMarketDayHigh") is not None else None,
                low_24h=float(meta["regularMarketDayLow"]) if meta.get("regularMarketDayLow") is not None else None,
                volume_24h=float(meta["regularMarketVolume"]) if meta.get("regularMarketVolume") is not None else None,
                timestamp=ts,
                provider=self.name,
                feed_type=feed,
                is_live=False,
                latency_note=note,
                market_status=status_info["status"],
            )
        except Exception as exc:
            self._healthy = False
            self._last_error = str(exc)
            raise MarketDataUnavailableError(f"Yahoo quote failed for {ysym}: {exc}") from exc

    async def fetch_history(self, asset: dict[str, Any], interval: str, limit: int = 200) -> list[Candle]:
        ysym = asset.get("yahoo_symbol")
        if not ysym:
            raise MarketDataUnavailableError(f"Asset {asset['symbol']} has no Yahoo symbol")
        if interval not in INTERVAL_RANGE_MAP:
            raise MarketDataUnavailableError(f"Interval {interval} unsupported by Yahoo provider")
        y_interval, y_range = INTERVAL_RANGE_MAP[interval]
        try:
            chart = await self._fetch_chart(ysym, y_interval, y_range)
            timestamps = chart.get("timestamp") or []
            quote = (chart.get("indicators", {}).get("quote") or [{}])[0]
            opens = quote.get("open") or []
            highs = quote.get("high") or []
            lows = quote.get("low") or []
            closes = quote.get("close") or []
            volumes = quote.get("volume") or []

            candles: list[Candle] = []
            for i, ts_unix in enumerate(timestamps):
                try:
                    o, h, l, c = opens[i], highs[i], lows[i], closes[i]
                    if None in (o, h, l, c):
                        continue
                    v = volumes[i] if i < len(volumes) and volumes[i] is not None else 0.0
                    open_ms = int(ts_unix) * 1000
                    candles.append(
                        Candle(
                            timestamp=datetime.fromtimestamp(int(ts_unix), tz=timezone.utc).isoformat(),
                            open_time_ms=open_ms,
                            open=float(o),
                            high=float(h),
                            low=float(l),
                            close=float(c),
                            volume=float(v),
                        )
                    )
                except (IndexError, TypeError, ValueError):
                    continue

            cleaned = clean_candles(candles)
            if interval == "4h" and len(cleaned) >= 4:
                cleaned = self._aggregate_4h(cleaned)
            if not cleaned:
                raise MarketDataUnavailableError(f"Yahoo returned no valid candles for {ysym}")
            return cleaned[-limit:]
        except Exception as exc:
            self._healthy = False
            self._last_error = str(exc)
            raise MarketDataUnavailableError(f"Yahoo history failed for {ysym}: {exc}") from exc

    @staticmethod
    def _aggregate_4h(candles: list[Candle]) -> list[Candle]:
        """Aggregate 1h bars into chronological 4h OHLCV buckets."""
        bucket_ms = 4 * 3600 * 1000
        buckets: dict[int, list[Candle]] = {}
        for c in candles:
            b = (c.open_time_ms // bucket_ms) * bucket_ms
            buckets.setdefault(b, []).append(c)
        out: list[Candle] = []
        for b in sorted(buckets.keys()):
            group = buckets[b]
            out.append(
                Candle(
                    timestamp=datetime.fromtimestamp(b / 1000, tz=timezone.utc).isoformat(),
                    open_time_ms=b,
                    open=group[0].open,
                    high=max(x.high for x in group),
                    low=min(x.low for x in group),
                    close=group[-1].close,
                    volume=sum(x.volume for x in group),
                )
            )
        return out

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
            notes="Delayed public market feed for NSE/BSE, US Equities, Forex, and Crypto fallback. Never labeled as real-time.",
        )
