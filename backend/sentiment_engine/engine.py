"""Financial news ingestion (Yahoo RSS + optional NewsAPI) and sentiment classification.

Uses real published news only — never generates fabricated headlines.
Supports optional FinBERT when ENABLE_FINBERT=true and transformers is installed;
otherwise uses a transparent financial lexicon classifier labeled 'lexicon_v1'.
"""

import logging
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional

import httpx

from config import get_settings
from database.db import SessionLocal, cache
from database.models import MarketNews

logger = logging.getLogger(__name__)

POSITIVE_WORDS = {
    "surge", "surges", "surging", "rally", "rallies", "gain", "gains", "bull", "bullish",
    "soar", "soars", "jump", "jumps", "climb", "climbs", "rise", "rises", "record", "high",
    "beat", "beats", "outperform", "upgrade", "upgraded", "growth", "profit", "profits",
    "breakout", "boost", "boosts", "positive", "strong", "optimism", "buy", "etf inflow",
    "inflows", "recovery", "rebound", "expansion", "approval", "approved", "adoption",
}

NEGATIVE_WORDS = {
    "fall", "falls", "falling", "drop", "drops", "plunge", "plunges", "crash", "crashes",
    "bear", "bearish", "decline", "declines", "loss", "losses", "miss", "misses", "downgrade",
    "downgraded", "risk", "risks", "warn", "warning", "selloff", "sell-off", "dump", "slump",
    "fear", "fears", "recession", "inflation", "tariff", "lawsuit", "hack", "outflow", "outflows",
    "cut", "cuts", "weak", "weakness", "volatility", "liquidation", "ban", "probe", "deficit",
}

_finbert_pipeline = None


def _classify_sentiment(text: str) -> tuple[str, float, str]:
    settings = get_settings()
    global _finbert_pipeline
    if settings.enable_finbert:
        try:
            if _finbert_pipeline is None:
                from transformers import pipeline  # type: ignore
                _finbert_pipeline = pipeline("sentiment-analysis", model="ProsusAI/finbert")
            out = _finbert_pipeline(text[:512])[0]
            lbl = out["label"].capitalize()
            if lbl not in ("Positive", "Negative", "Neutral"):
                lbl = "Neutral"
            score = float(out["score"]) * (1 if lbl == "Positive" else (-1 if lbl == "Negative" else 0))
            return lbl, round(score, 3), "finbert"
        except Exception as exc:
            logger.warning("FinBERT unavailable (%s); falling back to lexicon_v1.", exc)

    tl = text.lower()
    pos = sum(1 for w in POSITIVE_WORDS if w in tl)
    neg = sum(1 for w in NEGATIVE_WORDS if w in tl)
    total = pos + neg
    if total == 0:
        return "Neutral", 0.0, "lexicon_v1"
    score = (pos - neg) / total
    if score >= 0.25:
        return "Positive", round(score, 3), "lexicon_v1"
    if score <= -0.25:
        return "Negative", round(score, 3), "lexicon_v1"
    return "Neutral", round(score, 3), "lexicon_v1"


def _yahoo_ticker_for(symbol: Optional[str]) -> str:
    if not symbol:
        return "BTC-USD,^GSPC,^NSEI,AAPL"
    s = symbol.upper()
    mapping = {
        "BTCUSDT": "BTC-USD",
        "ETHUSDT": "ETH-USD",
        "SOLUSDT": "SOL-USD",
        "BNBUSDT": "BNB-USD",
        "NIFTY50": "^NSEI",
        "BANKNIFTY": "^NSEBANK",
        "SPX": "^GSPC",
        "IXIC": "^IXIC",
        "USDINR": "USDINR=X",
        "EURUSD": "EURUSD=X",
    }
    return mapping.get(s, s)


async def fetch_market_news(symbol: Optional[str] = None, limit: int = 15) -> list[dict[str, Any]]:
    cache_key = f"news:{symbol or 'ALL'}:{limit}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    settings = get_settings()
    items: list[dict[str, Any]] = []

    # 1. Optional NewsAPI if configured
    if settings.news_api_key:
        query = symbol.replace("USDT", "").replace(".NS", "") if symbol else "stock market OR bitcoin OR NIFTY OR NASDAQ"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(
                    "https://newsapi.org/v2/everything",
                    params={"q": query, "language": "en", "sortBy": "publishedAt", "pageSize": limit, "apiKey": settings.news_api_key},
                )
                r.raise_for_status()
                for art in r.json().get("articles", []):
                    title = art.get("title") or ""
                    url = art.get("url") or ""
                    if not title or not url:
                        continue
                    sent, score, model = _classify_sentiment(f"{title}. {art.get('description') or ''}")
                    items.append(
                        {
                            "headline": title,
                            "summary": (art.get("description") or "")[:240],
                            "source": (art.get("source") or {}).get("name") or "NewsAPI",
                            "url": url,
                            "sentiment": sent,
                            "sentiment_score": score,
                            "sentiment_model": model,
                            "relevant_assets": [symbol.upper()] if symbol else [],
                            "published_at": art.get("publishedAt"),
                        }
                    )
        except Exception as exc:
            logger.warning("NewsAPI failed: %s", exc)

    # 2. Yahoo Finance official public RSS feed (no API key needed)
    if len(items) < limit:
        yt = _yahoo_ticker_for(symbol)
        rss_url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={yt}&region=US&lang=en-US"
        try:
            async with httpx.AsyncClient(timeout=8.0, headers={"User-Agent": "Mozilla/5.0"}) as client:
                r = await client.get(rss_url)
                r.raise_for_status()
                root = ET.fromstring(r.text)
                for node in root.findall("./channel/item")[: limit * 2]:
                    title = (node.findtext("title") or "").strip()
                    link = (node.findtext("link") or "").strip()
                    desc = (node.findtext("description") or "").strip()
                    pub_raw = (node.findtext("pubDate") or "").strip()
                    if not title or not link:
                        continue
                    if any(x["url"] == link for x in items):
                        continue
                    pub_iso = None
                    if pub_raw:
                        try:
                            pub_iso = parsedate_to_datetime(pub_raw).astimezone(timezone.utc).isoformat()
                        except Exception:
                            pub_iso = None
                    sent, score, model = _classify_sentiment(f"{title}. {desc}")
                    items.append(
                        {
                            "headline": title,
                            "summary": desc[:260],
                            "source": "Yahoo Finance RSS",
                            "url": link,
                            "sentiment": sent,
                            "sentiment_score": score,
                            "sentiment_model": model,
                            "relevant_assets": [symbol.upper()] if symbol else [],
                            "published_at": pub_iso,
                        }
                    )
                    if len(items) >= limit:
                        break
        except Exception as exc:
            logger.warning("Yahoo Finance RSS fetch failed: %s", exc)

    # Persist real headlines into DB
    if items:
        session = SessionLocal()
        try:
            existing = {row[0] for row in session.query(MarketNews.url).all()}
            for it in items:
                if it["url"] in existing:
                    continue
                pub_dt = None
                if it.get("published_at"):
                    try:
                        pub_dt = datetime.fromisoformat(it["published_at"].replace("Z", "+00:00"))
                    except Exception:
                        pub_dt = None
                session.add(
                    MarketNews(
                        headline=it["headline"][:500],
                        summary=it.get("summary"),
                        source=it["source"][:120],
                        url=it["url"][:1000],
                        sentiment=it["sentiment"],
                        sentiment_score=it["sentiment_score"],
                        sentiment_model=it["sentiment_model"],
                        relevant_assets=it["relevant_assets"],
                        published_at=pub_dt,
                    )
                )
            session.commit()
        except Exception:
            session.rollback()
        finally:
            session.close()
        cache.set(cache_key, items, ttl_seconds=300)

    return items
