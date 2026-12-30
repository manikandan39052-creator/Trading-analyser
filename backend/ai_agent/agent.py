"""Conversational AI Trading Analyst Agent with strict tool grounding.

Architecture:
  User message -> Intent detection -> Execute verified backend tools
  -> (Optional Gemini/OpenAI LLM synthesis OR deterministic grounded report)
  -> Markdown response with timestamps, tool trace, and data freshness.

The LLM is NEVER permitted to invent prices, indicators, or ML probabilities.
"""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from ai_agent import tools as agent_tools
from config import get_settings
from market_providers.manager import SYMBOL_ALIASES, market_manager

logger = logging.getLogger(__name__)

# Ordered longest-first so "NIFTY 50" matches before "NIFTY"
_KNOWN_TOKENS = sorted(
    set(list(SYMBOL_ALIASES.keys()) + [
        "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT",
        "NIFTY50", "BANKNIFTY", "SENSEX", "RELIANCE.NS", "TCS.NS", "INFY.NS",
        "HDFCBANK.NS", "ICICIBANK.NS", "TATAMOTORS.NS", "SBIN.NS",
        "SPX", "IXIC", "AAPL", "NVDA", "MSFT", "TSLA", "GOOGL", "AMZN",
        "USDINR", "EURUSD", "GBPUSD", "USDJPY",
    ]),
    key=len,
    reverse=True,
)


def extract_symbols(text: str) -> list[str]:
    upper = text.upper()
    found: list[str] = []
    seen: set[str] = set()
    for token in _KNOWN_TOKENS:
        pattern = r"(?<![A-Z0-9])" + re.escape(token) + r"(?![A-Z0-9])"
        if re.search(pattern, upper):
            norm = market_manager.normalize_symbol(token)
            if norm not in seen:
                seen.add(norm)
                found.append(norm)
        if len(found) >= 3:
            break
    return found


def extract_interval(text: str, default: str = "1h") -> str:
    tl = text.lower()
    if any(k in tl for k in ("1 min", "1m ", "one min")):
        return "1m"
    if any(k in tl for k in ("5 min", "5m ", "five min")):
        return "5m"
    if any(k in tl for k in ("15 min", "15m")):
        return "15m"
    if any(k in tl for k in ("30 min", "30m")):
        return "30m"
    if any(k in tl for k in ("4 hour", "4h", "four hour")):
        return "4h"
    if any(k in tl for k in ("week", "1wk", "weekly")):
        return "1wk"
    if any(k in tl for k in ("daily", "1 day", "today", "1d", "this month")):
        return "1d"
    if any(k in tl for k in ("next hour", "1 hour", "1h", "hourly")):
        return "1h"
    return default


def detect_intent(text: str, symbols: list[str]) -> str:
    tl = text.lower()
    if any(k in tl for k in ("compare", " vs ", "versus", "difference between")) and len(symbols) >= 2:
        return "compare"
    if any(k in tl for k in ("summary", "overview", "how is the market", "market today", "why is the market")):
        return "market_summary"
    if any(k in tl for k in ("bullish", "strongest momentum", "top gain", "best stock", "buy opportunities")) and not symbols:
        return "scan_bullish"
    if any(k in tl for k in ("bearish", "falling", "weakest", "top los", "sell setup")) and not symbols:
        return "scan_bearish"
    if any(k in tl for k in ("news", "headline", "sentiment")):
        return "news"
    if any(k in tl for k in ("risk", "drawdown", "position size", "volatility")) and symbols:
        return "risk"
    if any(k in tl for k in ("support", "resistance", "rsi", "macd", "ema", "indicator")) and symbols:
        return "technical"
    if any(k in tl for k in ("signal", "buy or sell", "why did you", "should i buy", "should i sell")) and symbols:
        return "signal"
    if any(k in tl for k in ("predict", "forecast", "next hour", "probability", "ml ")) and symbols:
        return "predict"
    if any(k in tl for k in ("trend", "direction")) and symbols:
        return "trend"
    if symbols:
        return "full_analysis"
    if "bull" in tl or "momentum" in tl:
        return "scan_bullish"
    if "bear" in tl or "fall" in tl or "drop" in tl:
        return "scan_bearish"
    return "market_summary"


def _fmt_price(val: Optional[float], currency: str = "USD") -> str:
    if val is None:
        return "N/A"
    prefix = "₹" if currency == "INR" else ("¥" if currency == "JPY" else "$")
    if abs(val) >= 1000:
        return f"{prefix}{val:,.2f}"
    if abs(val) >= 1:
        return f"{prefix}{val:,.3f}"
    return f"{prefix}{val:,.5f}"


async def _synthesize_with_llm(user_message: str, history: list[dict[str, str]], tool_bundle: dict[str, Any]) -> Optional[str]:
    settings = get_settings()
    provider = (settings.llm_provider or "none").lower()
    system_prompt = (
        "You are TradeMind AI, an institutional-grade quantitative trading analyst. "
        "STRICT RULE: Use ONLY the verified JSON data in TOOL_OUTPUTS below. "
        "NEVER fabricate, estimate, or hallucinate any price, indicator, percentage, news headline, or probability not explicitly present in TOOL_OUTPUTS. "
        "Be concise, structured with clean Markdown headings and bullet points, cite data feed type (realtime vs delayed), "
        "and clearly note that probabilities do not guarantee profit."
    )
    context_text = f"VERIFIED TOOL_OUTPUTS:\n```json\n{json.dumps(tool_bundle, default=str)[:9000]}\n```\n\nUser question: {user_message}"

    if provider == "gemini" and settings.gemini_api_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
            contents = []
            for h in history[-6:]:
                role = "user" if h["role"] == "user" else "model"
                contents.append({"role": role, "parts": [{"text": h["content"][:1000]}]})
            contents.append({"role": "user", "parts": [{"text": context_text}]})
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.post(
                    url,
                    params={"key": settings.gemini_api_key},
                    json={"systemInstruction": {"parts": [{"text": system_prompt}]}, "contents": contents},
                )
                r.raise_for_status()
                cands = r.json().get("candidates") or []
                if cands:
                    return cands[0]["content"]["parts"][0]["text"]
        except Exception as exc:
            logger.warning("Gemini synthesis failed, using grounded template: %s", exc)

    if provider == "openai" and settings.openai_api_key:
        try:
            msgs = [{"role": "system", "content": system_prompt}]
            for h in history[-6:]:
                msgs.append({"role": h["role"], "content": h["content"][:1000]})
            msgs.append({"role": "user", "content": context_text})
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={"model": settings.openai_model, "messages": msgs, "temperature": 0.2},
                )
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
        except Exception as exc:
            logger.warning("OpenAI synthesis failed, using grounded template: %s", exc)

    return None


def _render_grounded_markdown(intent: str, tool_bundle: dict[str, Any], ts: str) -> str:
    """Build deterministic, verified Markdown analytical report strictly from backend tool outputs."""
    if intent == "compare" and "compare" in tool_bundle:
        cmp_d = tool_bundle["compare"]
        a, b = cmp_d["asset_a"], cmp_d["asset_b"]
        qa, qb = a["quote"], b["quote"]
        return (
            f"### Comparison: {qa['symbol']} vs {qb['symbol']} ({cmp_d['interval']})\n\n"
            f"| Metric | {qa['symbol']} | {qb['symbol']} |\n"
            f"|---|---|---|\n"
            f"| **Price** | {_fmt_price(qa['price'], qa['currency'])} ({qa['change_pct']:+.2f}%) | {_fmt_price(qb['price'], qb['currency'])} ({qb['change_pct']:+.2f}%) |\n"
            f"| **Trend** | **{a['trend']['trend']}** ({a['trend']['trend_score']:+.1f}) | **{b['trend']['trend']}** ({b['trend']['trend_score']:+.1f}) |\n"
            f"| **RSI (14)** | {a['indicators'].get('rsi_14')} ({a['indicators'].get('rsi_state')}) | {b['indicators'].get('rsi_14')} ({b['indicators'].get('rsi_state')}) |\n"
            f"| **MACD** | {a['indicators'].get('macd_crossover')} | {b['indicators'].get('macd_crossover')} |\n"
            f"| **Volatility (Ann.)** | {a['volatility_pct']:.1f}% | {b['volatility_pct']:.1f}% |\n"
            f"| **Risk Level** | {a['risk_level']} | {b['risk_level']} |\n"
            f"| **Feed** | `{qa['feed_type']}` ({qa['provider']}) | `{qb['feed_type']}` ({qb['provider']}) |\n\n"
            f"*Relative View:* **{qa['symbol'] if a['trend']['trend_score'] >= b['trend']['trend_score'] else qb['symbol']}** currently carries the stronger multi-factor trend score.\n\n"
            f"_Verified timestamp: {ts} • Analytical data only, not financial advice._"
        )

    if intent in ("scan_bullish", "scan_bearish"):
        key = "scan_bullish" if intent == "scan_bullish" else "scan_bearish"
        scan = tool_bundle.get(key, {})
        rows = scan.get("results") or []
        label = "Bullish Momentum" if intent == "scan_bullish" else "Bearish / Weakening"
        if not rows:
            return f"### {label} Scanner ({scan.get('interval', '1h')})\n\nNo assets currently meet the strict {label.lower()} criteria from verified market feeds.\n\n_Timestamp: {ts}_"
        lines = [f"### {label} Scanner ({scan.get('interval', '1h')})\n", "| Asset | Price | Trend | RSI | Vol Ratio | ROC (10) |", "|---|---|---|---|---|---|"]
        for r in rows[:8]:
            lines.append(
                f"| **{r['symbol']}** | {_fmt_price(r['price'], r['currency'])} | {r['trend']} | {r['rsi_14']} | {r['volume_ratio']}x | {r['roc_10_pct']:+.2f}% |"
            )
        lines.append(f"\n_Scanned {scan.get('count', 0)} verified assets at {ts}. Not investment advice._")
        return "\n".join(lines)

    if intent == "market_summary":
        parts = [f"### Live Global Market Summary\n*Generated: {ts}*\n"]
        quotes = tool_bundle.get("overview_quotes") or []
        if quotes:
            parts.append("| Benchmark | Price | 24h/Session Change | Feed |")
            parts.append("|---|---|---|---|")
            for q in quotes:
                parts.append(
                    f"| **{q['display_name']}** (`{q['symbol']}`) | {_fmt_price(q['price'], q['currency'])} | {q['change_pct']:+.2f}% | `{q['feed_type']}` |"
                )
        bull = (tool_bundle.get("scan_bullish") or {}).get("results") or []
        bear = (tool_bundle.get("scan_bearish") or {}).get("results") or []
        if bull:
            parts.append("\n**Top Bullish Setups:** " + ", ".join(f"`{x['symbol']}` ({x['trend']})" for x in bull[:4]))
        if bear:
            parts.append("**Top Bearish Setups:** " + ", ".join(f"`{x['symbol']}` ({x['trend']})" for x in bear[:4]))
        news = (tool_bundle.get("news") or {}).get("articles") or []
        if news:
            parts.append("\n**Latest Verified Headlines:**")
            for art in news[:3]:
                parts.append(f"- [{art['sentiment']}] {art['headline']} _({art['source']})_")
        parts.append("\n_Tip: Ask about any specific asset like \"Analyse Bitcoin right now\" or \"Compare BTC and ETH\"._")
        return "\n".join(parts)

    if intent == "news":
        articles = (tool_bundle.get("news") or {}).get("articles") or []
        if not articles:
            return f"### Market News Sentiment\n\nNo recent verified articles could be fetched right now.\n\n_Timestamp: {ts}_"
        pos = sum(1 for a in articles if a["sentiment"] == "Positive")
        neg = sum(1 for a in articles if a["sentiment"] == "Negative")
        neu = len(articles) - pos - neg
        lines = [
            f"### Financial News Sentiment\n**Breakdown:** Positive `{pos}` • Neutral `{neu}` • Negative `{neg}`\n",
        ]
        for a in articles[:6]:
            lines.append(f"- **[{a['sentiment']}]** {a['headline']} — _{a['source']} ({a['sentiment_model']})_")
        lines.append(f"\n_Fetched at {ts}._")
        return "\n".join(lines)

    # Single-asset analysis intents (full_analysis, technical, trend, predict, signal, risk)
    q = tool_bundle.get("price") or {}
    ta = tool_bundle.get("technical") or {}
    ind = ta.get("indicators") or {}
    tr = tool_bundle.get("trend") or {}
    pred = tool_bundle.get("prediction") or {}
    sig = tool_bundle.get("signal") or {}
    risk = tool_bundle.get("risk") or {}

    sym = q.get("symbol") or ta.get("symbol") or sig.get("symbol") or "Asset"
    curr = q.get("currency", "USD")
    header = f"### {q.get('display_name', sym)} (`{sym}`) — Live Analysis\n"
    if q:
        header += f"**Price:** {_fmt_price(q.get('price'), curr)} ({q.get('change_pct', 0):+.2f}%) • **Feed:** `{q.get('feed_type')}` via `{q.get('provider')}` • **Status:** `{q.get('market_status')}`\n"

    sections = [header]

    if sig:
        sections.append(
            f"#### AI Signal: **{sig['signal']}**  |  Confidence: **{sig['calibrated_confidence']:.1f}%**  |  Risk: **{sig['risk_level']}**\n"
            f"{sig['explanation']}\n"
            f"- **Invalidation:** {sig.get('invalidation_condition')}"
        )

    if tr:
        reasons_md = "\n".join(f"- **{r['factor']}** ({r['bias']}): {r['detail']}" for r in tr.get("reasons", [])[:5])
        sections.append(
            f"#### Market Trend: **{tr['trend']}** (Score: `{tr['trend_score']:+.1f}` / 100)\n{reasons_md}"
        )

    if ind:
        sup = ", ".join(str(x) for x in (ta.get("support_levels") or [])) or "N/A"
        res = ", ".join(str(x) for x in (ta.get("resistance_levels") or [])) or "N/A"
        sections.append(
            f"#### Technical Indicators ({ta.get('interval', '1h')})\n"
            f"- **RSI (14):** `{ind.get('rsi_14')}` ({ind.get('rsi_state')})\n"
            f"- **MACD:** `{ind.get('macd')}` / Signal `{ind.get('macd_signal')}` ({ind.get('macd_crossover')})\n"
            f"- **EMAs:** EMA9 `{ind.get('ema_9')}` • EMA20 `{ind.get('ema_20')}` • EMA50 `{ind.get('ema_50')}`\n"
            f"- **Bollinger Bands:** Lower `{ind.get('bb_lower')}` / Upper `{ind.get('bb_upper')}` (Pos `{ind.get('bb_position_pct')}%`)\n"
            f"- **Volume:** `{ind.get('volume_ratio')}x` 20-bar avg ({ind.get('volume_state')}) • **ATR(14):** `{ind.get('atr_14')}` (`{ind.get('atr_pct')}%`)\n"
            f"- **Support:** `{sup}`  |  **Resistance:** `{res}`"
        )

    if pred:
        if pred.get("status") == "ready" and pred.get("ensemble"):
            ens = pred["ensemble"]
            lines = [
                f"#### ML Model Ensemble ({pred.get('prediction_horizon')})",
                f"- **Ensemble:** UP `{ens['prob_up']*100:.1f}%` • SIDEWAYS `{ens['prob_sideways']*100:.1f}%` • DOWN `{ens['prob_down']*100:.1f}%` (Agreement `{ens['model_agreement_pct']:.0f}%`)",
            ]
            for _, m in (pred.get("models") or {}).items():
                extra = f" | Est. Ret: `{m['expected_return_pct']:+.2f}%`" if m.get("expected_return_pct") is not None else ""
                acc = (m.get("validation_metrics") or {}).get("accuracy")
                acc_txt = f" | Val Acc: `{acc*100:.1f}%`" if acc is not None else ""
                lines.append(
                    f"- **{m['name']}** (`{m['version']}`): UP `{m['prob_up']*100:.1f}%` / FLAT `{m['prob_sideways']*100:.1f}%` / DOWN `{m['prob_down']*100:.1f}%`{extra}{acc_txt}"
                )
            sections.append("\n".join(lines))
        else:
            sections.append(f"#### ML Predictions\n- Status: `{pred.get('status')}` — {pred.get('message')}")

    if risk:
        warn_txt = "\n".join(f"- Warning: {w}" for w in risk.get("warnings", []))
        sections.append(
            f"#### Risk Profile (**{risk['risk_level']}**, Score `{risk['risk_score']}/100`)\n"
            f"- **Annualized Volatility:** `{risk['historical_volatility_annualized_pct']}%` • **Max Drawdown:** `{risk['max_drawdown_pct']}%`\n"
            f"- **Expected Shortfall (CVaR 95%):** `{risk['expected_shortfall_95_pct']}%` • **ATR Stop:** `{risk['suggested_atr_stop_loss']}` • **2R Target:** `{risk['suggested_2r_target']}`"
            + (f"\n{warn_txt}" if warn_txt else "")
        )

    sections.append(f"_Verified at {ts}. All numbers sourced from TradeMind AI backend tools. Not financial advice._")
    return "\n\n".join(sections)


async def run_analyst_turn(
    user_message: str,
    history: list[dict[str, str]],
    default_interval: str = "1h",
) -> dict[str, Any]:
    """Execute intent detection, verified backend tool calls, and synthesize answer."""
    symbols = extract_symbols(user_message)
    interval = extract_interval(user_message, default=default_interval)
    intent = detect_intent(user_message, symbols)
    tools_used: list[str] = []
    tool_bundle: dict[str, Any] = {}
    freshness: dict[str, Any] = {"timestamp": datetime.now(timezone.utc).isoformat(), "sources": []}

    try:
        if intent == "compare":
            tools_used.append(f"compare_assets({symbols[0]}, {symbols[1]}, {interval})")
            res = await agent_tools.compare_assets(symbols[0], symbols[1], interval)
            tool_bundle["compare"] = res
            for k in ("asset_a", "asset_b"):
                q = res[k]["quote"]
                freshness["sources"].append({"symbol": q["symbol"], "provider": q["provider"], "feed_type": q["feed_type"]})

        elif intent == "scan_bullish":
            tools_used.append(f"scan_bullish_assets({interval})")
            tool_bundle["scan_bullish"] = await agent_tools.scan_bullish_assets(interval=interval)

        elif intent == "scan_bearish":
            tools_used.append(f"scan_bearish_assets({interval})")
            tool_bundle["scan_bearish"] = await agent_tools.scan_bearish_assets(interval=interval)

        elif intent == "news":
            sym = symbols[0] if symbols else None
            tools_used.append(f"get_market_news({sym or 'ALL'})")
            tool_bundle["news"] = await agent_tools.get_market_news(sym, limit=8)

        elif intent == "market_summary":
            tools_used.extend(["get_market_price(benchmarks)", "scan_bullish_assets()", "scan_bearish_assets()", "get_market_news()"])
            bench_syms = ["NIFTY50", "BANKNIFTY", "SPX", "IXIC", "BTCUSDT", "ETHUSDT", "USDINR"]
            quotes = await market_manager.get_quotes_batch(bench_syms)
            tool_bundle["overview_quotes"] = [quotes[s].to_dict() for s in bench_syms if s in quotes]
            freshness["sources"] = [{"symbol": q["symbol"], "provider": q["provider"], "feed_type": q["feed_type"]} for q in tool_bundle["overview_quotes"]]
            tool_bundle["scan_bullish"] = await agent_tools.scan_bullish_assets(interval="1d")
            tool_bundle["scan_bearish"] = await agent_tools.scan_bearish_assets(interval="1d")
            tool_bundle["news"] = await agent_tools.get_market_news(limit=4)

        else:
            sym = symbols[0] if symbols else "BTCUSDT"
            # Always fetch verified price first
            tools_used.append(f"get_market_price({sym})")
            q = await agent_tools.get_market_price(sym)
            tool_bundle["price"] = q
            freshness["sources"].append({"symbol": q["symbol"], "provider": q["provider"], "feed_type": q["feed_type"], "quote_ts": q["timestamp"]})

            if intent in ("full_analysis", "technical", "signal", "trend"):
                tools_used.append(f"analyse_technical_indicators({sym}, {interval})")
                tool_bundle["technical"] = await agent_tools.analyse_technical_indicators(sym, interval)

            if intent in ("full_analysis", "trend", "signal"):
                tools_used.append(f"detect_market_trend({sym}, {interval})")
                tool_bundle["trend"] = await agent_tools.detect_market_trend(sym, interval)

            if intent in ("full_analysis", "predict", "signal"):
                tools_used.append(f"predict_market_direction({sym}, {interval})")
                tool_bundle["prediction"] = await agent_tools.predict_market_direction(sym, interval)

            if intent in ("full_analysis", "risk", "signal"):
                tools_used.append(f"analyse_market_risk({sym}, {interval})")
                tool_bundle["risk"] = await agent_tools.analyse_market_risk(sym, interval)

            if intent in ("full_analysis", "signal"):
                tools_used.append(f"generate_trading_signal({sym}, {interval})")
                tool_bundle["signal"] = await agent_tools.get_full_signal(sym, interval)

    except Exception as exc:
        logger.warning("Agent tool execution error for intent=%s: %s", intent, exc)
        return {
            "reply": (
                f"I could not retrieve verified live data right now ({exc}). "
                "I will never invent prices or indicators when a market feed is unreachable. "
                "Please check backend provider connectivity and try again."
            ),
            "intent": intent,
            "tools_used": tools_used,
            "data_freshness": freshness,
            "llm_mode": "error_safe",
        }

    # Try external LLM synthesis first if configured; otherwise deterministic grounded report
    llm_reply = await _synthesize_with_llm(user_message, history, tool_bundle)
    if llm_reply:
        reply = llm_reply
        llm_mode = get_settings().llm_provider
    else:
        reply = _render_grounded_markdown(intent, tool_bundle, freshness["timestamp"])
        llm_mode = "grounded_tool_orchestrator"

    return {
        "reply": reply,
        "intent": intent,
        "tools_used": tools_used,
        "data_freshness": freshness,
        "llm_mode": llm_mode,
    }
