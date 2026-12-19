import hashlib
import re
from typing import Any, Optional
import requests
from django.conf import settings

POSITIVE_TERMS = {
    "surge", "growth", "beat", "beats", "record", "expansion", "upgrade", "profit",
    "dividend", "buyback", "rally", "strong", "gain", "outperform", "robust", "easing",
}
NEGATIVE_TERMS = {
    "drop", "decline", "miss", "misses", "downgrade", "loss", "cut", "investigation",
    "lawsuit", "tariff", "inflation", "slump", "weak", "warning", "default", "volatility",
}
SPECULATION_TERMS = {"rumor", "rumour", "could", "reportedly", "sources say", "may consider", "speculation"}
OPINION_TERMS = {"analyst", "brokerage", "target price", "estimates", "expects", "forecast", "consensus"}

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+", re.IGNORECASE),
]


def sanitize_untrusted_text(raw: str) -> str:
    """Strip prompt-injection patterns from external news or webpage text."""
    cleaned = raw or ""
    for pat in INJECTION_PATTERNS:
        cleaned = pat.sub("[REDACTED_UNTRUSTED_DIRECTIVE]", cleaned)
    return cleaned.strip()


def canonical_article_hash(headline: str, publisher: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", " ", (headline or "").lower()).strip()
    key = f"{publisher.lower().strip()}::{normalized}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def classify_article_sentiment(headline: str, summary: str) -> dict[str, Any]:
    text = sanitize_untrusted_text(f"{headline} {summary}").lower()
    words = set(re.findall(r"[a-z]+", text))
    pos_hits = len(words & POSITIVE_TERMS)
    neg_hits = len(words & NEGATIVE_TERMS)

    if pos_hits > neg_hits:
        label = "POSITIVE"
        conf = min(0.92, 0.58 + 0.08 * (pos_hits - neg_hits))
    elif neg_hits > pos_hits:
        label = "NEGATIVE"
        conf = min(0.92, 0.58 + 0.08 * (neg_hits - pos_hits))
    else:
        label = "NEUTRAL"
        conf = 0.62

    if any(t in text for t in SPECULATION_TERMS):
        epistemic = "SPECULATION"
    elif any(t in text for t in OPINION_TERMS):
        epistemic = "ANALYST_OPINION"
    else:
        epistemic = "CONFIRMED_FACT"

    return {
        "label": label,
        "confidence": round(conf, 2),
        "epistemic_type": epistemic,
        "rationale": f"Lexical rule match (positive cues={pos_hits}, negative cues={neg_hits}); classified as {epistemic}.",
    }


GLOSSARY: dict[str, str] = {
    "roe": (
        "Return on Equity (ROE) = (Net Income / Shareholders' Equity) * 100. "
        "It measures how much net profit a company generates per unit of equity capital. "
        "Higher ROE is generally favorable, but excessive debt can shrink equity and artificially inflate ROE."
    ),
    "roic": (
        "Return on Invested Capital (ROIC) = NOPAT / (Total Debt + Equity - Cash). "
        "Unlike ROE, ROIC evaluates operating profitability across both debt and equity capital."
    ),
    "p/e": (
        "P/E (Price-to-Earnings) = Share Price / EPS, whereas P/B (Price-to-Book) = Market Cap / Shareholders' Equity. "
        "P/E compares price to earnings flow (best for profitable firms); P/B compares price to accounting net asset value (often used for banks/financials)."
    ),
    "dividend": (
        "Dividend Yield = (Annual Dividend Per Share / Share Price) * 100, measuring cash yield relative to price. "
        "Dividend Payout Ratio = (Dividends Paid / Net Income) * 100, measuring what share of earnings is paid out. "
        "A high yield with a payout ratio above 100% can indicate sustainability risk."
    ),
}


def explain_financial_query(
    question: str,
    context: dict[str, Any],
) -> dict[str, Any]:
    """Answer user financial questions using verified backend data and citations.

    Falls back to deterministic rule-based explanations when LLM_API_KEY is unavailable.
    Never invents prices or ratios.
    """
    q_clean = question.strip()
    q_lower = q_clean.lower()
    citations = context.get("citations", [])

    llm_key = getattr(settings, "LLM_API_KEY", "")
    if llm_key:
        try:
            prompt = (
                "You are a factual financial analysis assistant. Use ONLY the verified JSON data below. "
                "Do NOT invent any numbers, do NOT guarantee future returns, and cite the sources listed.\n\n"
                f"DATA:\n{context}\n\nQUESTION: {q_clean}"
            )
            resp = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {llm_key}", "Content-Type": "application/json"},
                json={
                    "model": getattr(settings, "LLM_MODEL", "gpt-4o-mini"),
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.2,
                    "max_tokens": 450,
                },
                timeout=12,
            )
            if resp.status_code == 200:
                answer = resp.json()["choices"][0]["message"]["content"]
                return {
                    "mode": "LLM_GROUNDED",
                    "answer": answer,
                    "citations": citations,
                    "disclaimer": "AI explanation generated strictly from verified backend metrics; not investment advice.",
                }
        except Exception:
            pass

    # Deterministic rule-based fallback
    parts: list[str] = []
    if "roe" in q_lower and "roic" not in q_lower:
        parts.append(GLOSSARY["roe"])
    elif "p/e" in q_lower or "p/b" in q_lower or "price-to-book" in q_lower:
        parts.append(GLOSSARY["p/e"])
    elif "dividend" in q_lower or "payout" in q_lower:
        parts.append(GLOSSARY["dividend"])
    elif "roic" in q_lower:
        parts.append(GLOSSARY["roic"])

    inst = context.get("instrument")
    if inst:
        parts.append(
            f"Observed data for {inst['display_name']} ({inst['exchange']}:{inst['symbol']}, {inst['currency']}): "
            f"latest price {inst['price']} ({inst['change_pct']:+.2f}%), source: {inst['source']} as of {inst['as_of']}."
        )
        ratios = context.get("ratios", {})
        if ratios:
            parts.append(
                f"Key ratios ({ratios.get('period_label', 'Latest')}): "
                f"P/E {ratios.get('pe_ratio', 'N/A')}, ROE {ratios.get('roe', 'N/A')}, "
                f"Operating Margin {ratios.get('operating_margin', 'N/A')}, D/E {ratios.get('debt_to_equity', 'N/A')}."
            )
        headlines = context.get("recent_headlines", [])
        if headlines:
            parts.append(
                "Related news context: "
                + "; ".join(f"[{h['publisher']}] {h['headline']} ({h['sentiment']})" for h in headlines[:3])
            )

    gold = context.get("gold")
    if gold and ("gold" in q_lower or not inst):
        parts.append(
            f"Gold snapshot ({gold['city']}): 24K domestic quote is ₹{gold['domestic_24k_per_10g_inr']}/10g, "
            f"international spot is ${gold['intl_spot_usd_per_oz']}/oz at USD/INR {gold['usd_inr_rate']}. "
            "Weekly direction depends primarily on USD/INR moves, US Treasury yields/DXY, and domestic import/festive premiums."
        )

    if not parts:
        parts.append(
            "Ask about a specific stock's movement, strengths/weaknesses, valuation ratios (P/E, P/B, ROE, ROIC, Dividend Payout), "
            "gold drivers, or portfolio stress scenarios. All explanations use timestamped backend observations."
        )

    return {
        "mode": "RULE_BASED_FALLBACK",
        "answer": "\n\n".join(parts),
        "citations": citations,
        "disclaimer": (
            "Rule-based grounded explanation (configure LLM_API_KEY for conversational LLM synthesis). "
            "Reflects observed/demo data and statistical formulas only; not financial advice."
        ),
    }
