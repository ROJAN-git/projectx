from typing import Any, Optional
from apps.companies.models import Company
from apps.market_data.models import Instrument, QuoteSnapshot
from .models import FinancialStatement


RATIO_METADATA: dict[str, dict[str, str]] = {
    "pe_ratio": {
        "name": "P/E Ratio (Trailing)",
        "unit": "x",
        "formula": "Share Price / Trailing 12M EPS",
        "explanation": "Shows how many currency units investors pay for 1 unit of annual earnings.",
        "favorable_direction": "lower (context-dependent)",
        "misleading_when": "Earnings are negative, cyclically depressed, or distorted by one-time gains.",
    },
    "forward_pe": {
        "name": "Forward P/E",
        "unit": "x",
        "formula": "Share Price / Forward Consensus EPS Estimate",
        "explanation": "Compares the current price against expected earnings over the next 12 months.",
        "favorable_direction": "lower (context-dependent)",
        "misleading_when": "Analyst EPS estimates are overly optimistic or subject to rapid downward revisions.",
    },
    "pb_ratio": {
        "name": "Price-to-Book (P/B)",
        "unit": "x",
        "formula": "Market Capitalization / Shareholders' Equity",
        "explanation": "Compares market value to accounting net asset value (book value).",
        "favorable_direction": "lower (context-dependent)",
        "misleading_when": "Asset-light software/services firms with high intangible value or negative equity from buybacks.",
    },
    "ps_ratio": {
        "name": "Price-to-Sales (P/S)",
        "unit": "x",
        "formula": "Market Capitalization / Annual Revenue",
        "explanation": "Values the company relative to top-line revenue; useful when earnings are temporarily negative.",
        "favorable_direction": "lower (context-dependent)",
        "misleading_when": "Ignores profit margins and debt load; low P/S with chronic losses is not cheap.",
    },
    "ev_ebitda": {
        "name": "EV / EBITDA",
        "unit": "x",
        "formula": "(Market Cap + Total Debt - Cash) / EBITDA",
        "explanation": "Capital-structure-neutral valuation multiple comparing enterprise value to operating cash profit.",
        "favorable_direction": "lower (context-dependent)",
        "misleading_when": "Capital-intensive businesses with heavy recurring CapEx or lease obligations.",
    },
    "roe": {
        "name": "Return on Equity (ROE)",
        "unit": "%",
        "formula": "(Net Income / Shareholders' Equity) * 100",
        "explanation": "Measures profit generated per unit of shareholders' equity.",
        "favorable_direction": "higher",
        "misleading_when": "High leverage (debt) artificially shrinks equity and inflates ROE.",
    },
    "roa": {
        "name": "Return on Assets (ROA)",
        "unit": "%",
        "formula": "(Net Income / Total Assets) * 100",
        "explanation": "Measures how efficiently total assets generate net profit.",
        "favorable_direction": "higher",
        "misleading_when": "Comparing asset-heavy banks/utilities directly against software firms.",
    },
    "roic": {
        "name": "Return on Invested Capital (ROIC)",
        "unit": "%",
        "formula": "(NOPAT / (Total Debt + Equity - Cash)) * 100",
        "explanation": "Shows return earned on all debt and equity capital invested in core operations.",
        "favorable_direction": "higher",
        "misleading_when": "Large goodwill from acquisitions or unusually large idle cash balances distort invested capital.",
    },
    "gross_margin": {
        "name": "Gross Margin",
        "unit": "%",
        "formula": "(Gross Profit / Revenue) * 100",
        "explanation": "Percentage of revenue retained after direct cost of goods or services.",
        "favorable_direction": "higher",
        "misleading_when": "Accounting classification of R&D vs COGS varies across industries.",
    },
    "operating_margin": {
        "name": "Operating Margin",
        "unit": "%",
        "formula": "(Operating Income / Revenue) * 100",
        "explanation": "Share of revenue remaining after operating expenses, before interest and taxes.",
        "favorable_direction": "higher",
        "misleading_when": "One-off restructuring charges or cyclical peak pricing distort a single year.",
    },
    "net_margin": {
        "name": "Net Profit Margin",
        "unit": "%",
        "formula": "(Net Income / Revenue) * 100",
        "explanation": "Bottom-line percentage of revenue kept as net profit.",
        "favorable_direction": "higher",
        "misleading_when": "Non-operating income, asset sales, or unusual tax credits boost net income temporarily.",
    },
    "debt_to_equity": {
        "name": "Debt-to-Equity",
        "unit": "x",
        "formula": "Total Debt / Shareholders' Equity",
        "explanation": "Measures financial leverage comparing borrowed funds to owners' equity.",
        "favorable_direction": "lower",
        "misleading_when": "Banks naturally carry high liabilities; negative equity breaks the ratio sign.",
    },
    "current_ratio": {
        "name": "Current Ratio",
        "unit": "x",
        "formula": "Current Assets / Current Liabilities",
        "explanation": "Short-term liquidity buffer measuring ability to cover obligations due within 12 months.",
        "favorable_direction": "higher (above 1.0x)",
        "misleading_when": "Current assets are tied up in slow-moving or obsolete inventory.",
    },
    "quick_ratio": {
        "name": "Quick Ratio",
        "unit": "x",
        "formula": "(Current Assets - Inventory) / Current Liabilities",
        "explanation": "Conservative short-term liquidity ratio excluding inventory.",
        "favorable_direction": "higher (above 1.0x)",
        "misleading_when": "Receivables collection delays or negative working-capital retail models.",
    },
    "interest_coverage": {
        "name": "Interest Coverage",
        "unit": "x",
        "formula": "Operating Income (EBIT) / Interest Expense",
        "explanation": "How many times operating profit covers annual interest payments.",
        "favorable_direction": "higher",
        "misleading_when": "Variable-rate debt matures soon at higher interest rates.",
    },
    "eps": {
        "name": "Earnings Per Share (EPS)",
        "unit": "currency",
        "formula": "Reported Net Income / Weighted Diluted Shares",
        "explanation": "Profit attributable to each share of stock.",
        "favorable_direction": "higher",
        "misleading_when": "Share buybacks boost EPS even when total net profit is flat.",
    },
    "earnings_growth": {
        "name": "Earnings Growth (YoY)",
        "unit": "%",
        "formula": "((Current Net Income - Prior Net Income) / |Prior Net Income|) * 100",
        "explanation": "Year-over-year percentage change in net earnings.",
        "favorable_direction": "higher",
        "misleading_when": "Base year had near-zero or negative earnings, exaggerating percentage change.",
    },
    "revenue_growth": {
        "name": "Revenue Growth (YoY)",
        "unit": "%",
        "formula": "((Current Revenue - Prior Revenue) / Prior Revenue) * 100",
        "explanation": "Year-over-year top-line sales growth rate.",
        "favorable_direction": "higher",
        "misleading_when": "Growth driven purely by unprofitable discounting or acquisitions.",
    },
    "fcf_yield": {
        "name": "Free Cash Flow Yield",
        "unit": "%",
        "formula": "(Free Cash Flow / Market Capitalization) * 100",
        "explanation": "Cash generated after CapEx relative to market value.",
        "favorable_direction": "higher",
        "misleading_when": "CapEx was temporarily deferred to flatter short-term free cash flow.",
    },
    "dividend_yield": {
        "name": "Dividend Yield",
        "unit": "%",
        "formula": "(Annual Dividend Per Share / Share Price) * 100",
        "explanation": "Annual cash dividend income as a percentage of current share price.",
        "favorable_direction": "context_dependent",
        "misleading_when": "Very high yield may signal a falling stock price and an unsustainable dividend cut risk.",
    },
    "dividend_payout_ratio": {
        "name": "Dividend Payout Ratio",
        "unit": "%",
        "formula": "(Dividends Paid / Net Income) * 100",
        "explanation": "Share of net earnings distributed to shareholders as dividends.",
        "favorable_direction": "balanced (20%-60%)",
        "misleading_when": "Exceeding 100% or paid during negative earnings means debt/cash funded the dividend.",
    },
    "peg_ratio": {
        "name": "PEG Ratio",
        "unit": "x",
        "formula": "P/E Ratio / Expected Annual EPS Growth (%)",
        "explanation": "Adjusts the P/E multiple for expected earnings growth rate.",
        "favorable_direction": "lower (around <= 1.0x-1.5x)",
        "misleading_when": "Growth estimates are unreliable, cyclical, or negative.",
    },
}


def _to_float(val) -> Optional[float]:
    if val is None:
        return None
    return float(val)


def _safe_div(num: Optional[float], den: Optional[float]) -> Optional[float]:
    if num is None or den is None or den == 0:
        return None
    return num / den


def _format_value(val: Optional[float], unit: str, currency: str) -> str:
    if val is None:
        return "N/A"
    if unit == "%":
        return f"{val:.2f}%"
    if unit == "x":
        return f"{val:.2f}x"
    if unit == "currency":
        sym = "₹" if currency == "INR" else "$"
        return f"{sym}{val:.2f}"
    return f"{val:.2f}"


def _build_ratio_entry(
    key: str,
    value: Optional[float],
    status: str,
    currency: str,
    period_label: str,
    data_quality: str,
    historical_trend: list[dict[str, Any]],
    industry_benchmark: Optional[float] = None,
) -> dict[str, Any]:
    meta = RATIO_METADATA[key]
    unit = meta["unit"]
    rounded = round(value, 2) if value is not None else None
    return {
        "key": key,
        "name": meta["name"],
        "value": rounded,
        "display_value": _format_value(rounded, unit, currency) if rounded is not None else "N/A",
        "status": status,
        "unit": currency if unit == "currency" else unit,
        "formula": meta["formula"],
        "explanation": meta["explanation"],
        "favorable_direction": meta["favorable_direction"],
        "misleading_when": meta["misleading_when"],
        "data_period": period_label,
        "data_quality": data_quality,
        "historical_trend": historical_trend,
        "industry_benchmark": round(industry_benchmark, 2) if industry_benchmark is not None else None,
    }


def _compute_single_period_values(
    stmt: FinancialStatement,
    prior: Optional[FinancialStatement],
    price: Optional[float],
    market_cap: Optional[float],
) -> dict[str, tuple[Optional[float], str]]:
    rev = _to_float(stmt.revenue)
    gp = _to_float(stmt.gross_profit)
    ebit = _to_float(stmt.operating_income)
    ebitda = _to_float(stmt.ebitda)
    interest = _to_float(stmt.interest_expense)
    ni = _to_float(stmt.net_income)
    eps = _to_float(stmt.eps)
    fwd_eps = _to_float(stmt.forward_eps_estimate)
    growth_est = _to_float(stmt.expected_earnings_growth_pct)
    assets = _to_float(stmt.total_assets)
    curr_assets = _to_float(stmt.current_assets)
    inv = _to_float(stmt.inventory) or 0.0
    cash = _to_float(stmt.cash_and_equivalents) or 0.0
    curr_liab = _to_float(stmt.current_liabilities)
    debt = _to_float(stmt.total_debt) or 0.0
    equity = _to_float(stmt.shareholders_equity)
    fcf = _to_float(stmt.free_cash_flow)
    div_paid = _to_float(stmt.dividends_paid)
    dps = _to_float(stmt.dividend_per_share)

    res: dict[str, tuple[Optional[float], str]] = {}

    # 1. P/E
    if price is None or eps is None:
        res["pe_ratio"] = (None, "N/A (Missing price or EPS)")
    elif eps <= 0:
        res["pe_ratio"] = (None, "N/A (Negative or zero earnings)")
    else:
        res["pe_ratio"] = (price / eps, "OK")

    # 2. Forward P/E
    if price is None or fwd_eps is None:
        res["forward_pe"] = (None, "N/A (Missing forward EPS estimate)")
    elif fwd_eps <= 0:
        res["forward_pe"] = (None, "N/A (Negative forward EPS estimate)")
    else:
        res["forward_pe"] = (price / fwd_eps, "OK")

    # 3. Price-to-Book
    if market_cap is None or equity is None:
        res["pb_ratio"] = (None, "N/A (Missing market cap or equity)")
    elif equity <= 0:
        res["pb_ratio"] = (None, "N/A (Negative or zero book equity)")
    else:
        res["pb_ratio"] = (market_cap / equity, "OK")

    # 4. Price-to-Sales
    if market_cap is None or rev is None or rev <= 0:
        res["ps_ratio"] = (None, "N/A (Missing or non-positive revenue)")
    else:
        res["ps_ratio"] = (market_cap / rev, "OK")

    # 5. EV/EBITDA
    if market_cap is None or ebitda is None:
        res["ev_ebitda"] = (None, "N/A (Missing market cap or EBITDA)")
    elif ebitda <= 0:
        res["ev_ebitda"] = (None, "N/A (Non-positive EBITDA)")
    else:
        ev = market_cap + debt - cash
        res["ev_ebitda"] = (ev / ebitda, "OK")

    # 6. ROE
    if ni is None or equity is None:
        res["roe"] = (None, "N/A (Missing net income or equity)")
    elif equity <= 0:
        res["roe"] = (None, "N/A (Negative or zero shareholders' equity)")
    else:
        res["roe"] = ((ni / equity) * 100.0, "OK")

    # 7. ROA
    if ni is None or assets is None or assets <= 0:
        res["roa"] = (None, "N/A (Missing or non-positive assets)")
    else:
        res["roa"] = ((ni / assets) * 100.0, "OK")

    # 8. ROIC (NOPAT approximated as EBIT * (1 - 0.25) when statutory tax not separated)
    invested_capital = (debt + equity - cash) if equity is not None else None
    if ebit is None or invested_capital is None or invested_capital <= 0:
        res["roic"] = (None, "N/A (Non-positive invested capital or missing EBIT)")
    else:
        nopat = ebit * 0.75
        res["roic"] = ((nopat / invested_capital) * 100.0, "OK")

    # 9-11. Margins
    res["gross_margin"] = (
        ((gp / rev) * 100.0, "OK")
        if gp is not None and rev and rev > 0
        else (None, "N/A (Missing gross profit or revenue)")
    )
    res["operating_margin"] = (
        ((ebit / rev) * 100.0, "OK")
        if ebit is not None and rev and rev > 0
        else (None, "N/A (Missing operating income or revenue)")
    )
    res["net_margin"] = (
        ((ni / rev) * 100.0, "OK")
        if ni is not None and rev and rev > 0
        else (None, "N/A (Missing net income or revenue)")
    )

    # 12. Debt-to-Equity
    if equity is None or equity <= 0:
        res["debt_to_equity"] = (None, "N/A (Zero or negative shareholders' equity)")
    else:
        res["debt_to_equity"] = (debt / equity, "OK")

    # 13. Current Ratio
    if curr_assets is None or curr_liab is None or curr_liab <= 0:
        res["current_ratio"] = (None, "N/A (Missing current balance sheet items)")
    else:
        res["current_ratio"] = (curr_assets / curr_liab, "OK")

    # 14. Quick Ratio
    if curr_assets is None or curr_liab is None or curr_liab <= 0:
        res["quick_ratio"] = (None, "N/A (Missing current balance sheet items)")
    else:
        res["quick_ratio"] = ((curr_assets - inv) / curr_liab, "OK")

    # 15. Interest Coverage
    if ebit is None or interest is None:
        res["interest_coverage"] = (None, "N/A (Missing EBIT or interest expense)")
    elif interest <= 0:
        res["interest_coverage"] = (None, "N/A (Zero/negligible interest expense)")
    else:
        res["interest_coverage"] = (ebit / interest, "OK")

    # 16. EPS
    res["eps"] = (eps, "OK") if eps is not None else (None, "N/A (Missing EPS)")

    # 17. Earnings Growth
    if prior and ni is not None and prior.net_income is not None and float(prior.net_income) != 0:
        p_ni = float(prior.net_income)
        res["earnings_growth"] = (((ni - p_ni) / abs(p_ni)) * 100.0, "OK")
    else:
        res["earnings_growth"] = (None, "N/A (Prior period earnings unavailable)")

    # 18. Revenue Growth
    if prior and rev is not None and prior.revenue is not None and float(prior.revenue) > 0:
        p_rev = float(prior.revenue)
        res["revenue_growth"] = (((rev - p_rev) / p_rev) * 100.0, "OK")
    else:
        res["revenue_growth"] = (None, "N/A (Prior period revenue unavailable)")

    # 19. Free Cash Flow Yield
    if fcf is None or market_cap is None or market_cap <= 0:
        res["fcf_yield"] = (None, "N/A (Missing FCF or market cap)")
    else:
        res["fcf_yield"] = ((fcf / market_cap) * 100.0, "OK")

    # 20. Dividend Yield
    if price is None or price <= 0 or dps is None:
        res["dividend_yield"] = (None, "N/A (Missing price or dividend per share)")
    else:
        res["dividend_yield"] = ((dps / price) * 100.0, "OK")

    # 21. Dividend Payout Ratio
    if div_paid is None or ni is None:
        res["dividend_payout_ratio"] = (None, "N/A (Missing dividend or net income)")
    elif ni <= 0:
        res["dividend_payout_ratio"] = (None, "N/A (Negative or zero net income)")
    else:
        res["dividend_payout_ratio"] = ((abs(div_paid) / ni) * 100.0, "OK")

    # 22. PEG Ratio
    pe_val = res["pe_ratio"][0]
    if pe_val is None or growth_est is None or growth_est <= 0:
        res["peg_ratio"] = (None, "N/A (Requires positive P/E and positive growth estimate)")
    else:
        res["peg_ratio"] = (pe_val / growth_est, "OK")

    return res


def compute_instrument_ratios(
    instrument: Instrument,
    sector_benchmarks: Optional[dict[str, float]] = None,
) -> dict[str, Any]:
    """Compute all 22 required ratios and transparent 8-pillar company quality scores."""
    company: Optional[Company] = instrument.company
    if not company:
        return {
            "instrument_id": instrument.id,
            "available": False,
            "reason": "No corporate fundamental entity linked to this instrument.",
            "ratios": [],
            "quality_analysis": None,
        }

    annual_stmts = list(
        FinancialStatement.objects.filter(company=company, period_type="ANNUAL").order_by(
            "-period_end_date"
        )
    )
    if not annual_stmts:
        return {
            "instrument_id": instrument.id,
            "available": False,
            "reason": "Insufficient annual financial statements to compute ratios.",
            "ratios": [],
            "quality_analysis": None,
        }

    quote: Optional[QuoteSnapshot] = getattr(instrument, "quote", None)
    price = float(quote.price) if quote else None
    market_cap = float(quote.market_cap) if (quote and quote.market_cap) else None
    if market_cap is None and price is not None and instrument.shares_outstanding:
        market_cap = price * float(instrument.shares_outstanding)

    latest = annual_stmts[0]
    prior = annual_stmts[1] if len(annual_stmts) > 1 else None
    latest_vals = _compute_single_period_values(latest, prior, price, market_cap)

    # Historical trends across available annual statements (oldest -> newest)
    ordered = list(reversed(annual_stmts))
    trend_map: dict[str, list[dict[str, Any]]] = {k: [] for k in RATIO_METADATA}
    for idx, st in enumerate(ordered):
        prev_st = ordered[idx - 1] if idx > 0 else None
        vals = _compute_single_period_values(st, prev_st, price, market_cap)
        for key, (val, _) in vals.items():
            trend_map[key].append(
                {
                    "period": st.fiscal_label,
                    "value": round(val, 2) if val is not None else None,
                }
            )

    benchmarks = sector_benchmarks or {}
    quality_tag = (
        f"Demo Statement Data ({latest.source})"
        if latest.is_demo_data
        else f"Verified Statement ({latest.source})"
    )

    ratios_list = []
    for key in RATIO_METADATA:
        val, status = latest_vals[key]
        ratios_list.append(
            _build_ratio_entry(
                key=key,
                value=val,
                status=status,
                currency=instrument.currency,
                period_label=latest.fiscal_label,
                data_quality=quality_tag,
                historical_trend=trend_map[key],
                industry_benchmark=benchmarks.get(key),
            )
        )

    quality_analysis = compute_company_quality_pillars(latest_vals, annual_stmts)

    return {
        "instrument_id": instrument.id,
        "symbol": instrument.symbol,
        "exchange": instrument.exchange.code,
        "currency": instrument.currency,
        "period_type": "ANNUAL",
        "period_label": latest.fiscal_label,
        "available": True,
        "is_demo_data": latest.is_demo_data,
        "source": latest.source,
        "ratios": ratios_list,
        "quality_analysis": quality_analysis,
    }


def _clamp_score(val: float, low: float = 0.0, high: float = 100.0) -> float:
    return round(max(low, min(high, val)), 1)


def compute_company_quality_pillars(
    latest_vals: dict[str, tuple[Optional[float], str]],
    annual_stmts: list[FinancialStatement],
) -> dict[str, Any]:
    """Transparent, configurable 8-pillar company quality assessment.

    Scores are descriptive summaries of historical fundamentals and NEVER a buy/sell guarantee.
    """

    def val(k: str) -> Optional[float]:
        return latest_vals.get(k, (None, ""))[0]

    roe = val("roe")
    roic = val("roic")
    op_margin = val("operating_margin")
    de = val("debt_to_equity")
    curr = val("current_ratio")
    ic = val("interest_coverage")
    pe = val("pe_ratio")
    fcf_yield = val("fcf_yield")
    rev_g = val("revenue_growth")
    earn_g = val("earnings_growth")
    div_yield = val("dividend_yield")
    payout = val("dividend_payout_ratio")

    # 1. Profitability
    prof_parts = []
    if roe is not None:
        prof_parts.append(min(100.0, max(0.0, roe * 3.5)))
    if op_margin is not None:
        prof_parts.append(min(100.0, max(0.0, op_margin * 3.0)))
    if roic is not None:
        prof_parts.append(min(100.0, max(0.0, roic * 3.5)))
    profitability_score = _clamp_score(sum(prof_parts) / len(prof_parts)) if prof_parts else 50.0

    # 2. Financial strength
    fin_parts = []
    if de is not None:
        fin_parts.append(max(0.0, 100.0 - de * 35.0))
    if curr is not None:
        fin_parts.append(min(100.0, curr * 45.0))
    if ic is not None:
        fin_parts.append(min(100.0, ic * 8.0))
    strength_score = _clamp_score(sum(fin_parts) / len(fin_parts)) if fin_parts else 50.0

    # 3. Valuation (higher score = relatively cheaper historical multiple; not an investment guarantee)
    val_parts = []
    if pe is not None:
        val_parts.append(max(10.0, min(95.0, 105.0 - pe * 1.8)))
    if fcf_yield is not None:
        val_parts.append(min(100.0, max(10.0, fcf_yield * 14.0)))
    valuation_score = _clamp_score(sum(val_parts) / len(val_parts)) if val_parts else 50.0

    # 4. Growth
    growth_parts = []
    if rev_g is not None:
        growth_parts.append(min(100.0, max(5.0, 40.0 + rev_g * 2.2)))
    if earn_g is not None:
        growth_parts.append(min(100.0, max(5.0, 40.0 + earn_g * 1.8)))
    growth_score = _clamp_score(sum(growth_parts) / len(growth_parts)) if growth_parts else 50.0

    # 5. Cash-flow quality (FCF / Net Income conversion)
    latest = annual_stmts[0]
    cf_score = 50.0
    if latest.free_cash_flow is not None and latest.net_income is not None and float(latest.net_income) > 0:
        conversion = float(latest.free_cash_flow) / float(latest.net_income)
        cf_score = _clamp_score(conversion * 75.0)

    # 6. Dividend sustainability
    div_score = 50.0
    if div_yield is not None and div_yield > 0 and payout is not None:
        if 15.0 <= payout <= 65.0:
            div_score = 82.0
        elif payout < 15.0:
            div_score = 72.0
        elif payout <= 90.0:
            div_score = 58.0
        else:
            div_score = 30.0
    elif div_yield == 0 or div_yield is None:
        div_score = 45.0

    # 7. Earnings consistency (count profitable years out of available annuals)
    profitable_years = sum(1 for s in annual_stmts if s.net_income is not None and float(s.net_income) > 0)
    consistency_score = _clamp_score((profitable_years / max(len(annual_stmts), 1)) * 100.0)

    # 8. Risk (balance sheet + earnings volatility proxy; higher = lower balance-sheet risk)
    risk_score = _clamp_score((strength_score * 0.65) + (consistency_score * 0.35))

    pillars = [
        {
            "pillar": "Profitability",
            "score": profitability_score,
            "evidence": f"ROE {roe:.1f}%, Operating Margin {op_margin:.1f}%"
            if roe is not None and op_margin is not None
            else "Partial profitability data",
        },
        {
            "pillar": "Financial Strength",
            "score": strength_score,
            "evidence": f"D/E {de:.2f}x, Current Ratio {curr:.2f}x"
            if de is not None and curr is not None
            else "Partial balance-sheet liquidity data",
        },
        {
            "pillar": "Valuation Attractiveness",
            "score": valuation_score,
            "evidence": f"P/E {pe:.1f}x, FCF Yield {fcf_yield:.2f}%"
            if pe is not None and fcf_yield is not None
            else "Partial valuation metrics",
        },
        {
            "pillar": "Growth",
            "score": growth_score,
            "evidence": f"Revenue YoY {rev_g:.1f}%, Earnings YoY {earn_g:.1f}%"
            if rev_g is not None and earn_g is not None
            else "Prior period comparison limited",
        },
        {
            "pillar": "Cash-Flow Quality",
            "score": cf_score,
            "evidence": "Free cash flow conversion vs reported net income.",
        },
        {
            "pillar": "Dividend Sustainability",
            "score": div_score,
            "evidence": f"Payout {payout:.1f}%" if payout is not None else "No active dividend or N/A",
        },
        {
            "pillar": "Earnings Consistency",
            "score": consistency_score,
            "evidence": f"{profitable_years} of {len(annual_stmts)} tracked fiscal periods profitable.",
        },
        {
            "pillar": "Balance-Sheet Risk Resilience",
            "score": risk_score,
            "evidence": "Composite of leverage, liquidity, and earnings stability.",
        },
    ]

    overall = round(sum(p["score"] for p in pillars) / len(pillars), 1)
    return {
        "overall_composite_score": overall,
        "methodology": "Equal-weighted 8-pillar fundamental heuristic (0-100 scale, configurable).",
        "disclaimer": (
            "Composite scores summarize historical financial statements only. "
            "They are not buy/sell recommendations and never guarantee future returns."
        ),
        "pillars": pillars,
    }
