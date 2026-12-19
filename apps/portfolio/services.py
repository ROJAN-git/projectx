from collections import deque
from decimal import Decimal
from typing import Any
from apps.market_data.models import CurrencyRate, HistoricalPrice
from .models import Portfolio, PortfolioTransaction


def _fx_factor(src_ccy: str, dst_ccy: str, usd_inr: float) -> float:
    if src_ccy == dst_ccy:
        return 1.0
    if src_ccy == "USD" and dst_ccy == "INR":
        return usd_inr
    if src_ccy == "INR" and dst_ccy == "USD":
        return 1.0 / usd_inr
    return 1.0


def compute_portfolio_summary(portfolio: Portfolio) -> dict[str, Any]:
    """Compute positions, cost basis (Weighted Avg or FIFO), realized/unrealized P&L, cash & exposures."""
    txs = list(
        PortfolioTransaction.objects.select_related(
            "instrument",
            "instrument__exchange",
            "instrument__exchange__market",
            "instrument__company",
            "instrument__quote",
        )
        .filter(portfolio=portfolio)
        .order_by("tx_date", "id")
    )

    fx_row = CurrencyRate.objects.filter(base_currency="USD", quote_currency="INR").first()
    usd_inr = float(fx_row.rate) if fx_row else 84.65
    base_ccy = portfolio.base_currency
    method = portfolio.cost_basis_method

    # State per instrument_id
    positions: dict[int, dict[str, Any]] = {}
    cash_balance = 0.0
    net_deposits = 0.0
    realized_pnl_total = 0.0
    dividend_income_total = 0.0

    for tx in txs:
        fx = _fx_factor(tx.currency, base_ccy, usd_inr)
        qty = float(tx.quantity)
        px = float(tx.price)
        fees = float(tx.fees) * fx
        taxes = float(tx.taxes) * fx
        amt = float(tx.amount) * fx

        if tx.tx_type == "DEPOSIT":
            val = amt if amt > 0 else (qty * px * fx)
            cash_balance += val
            net_deposits += val
            continue
        if tx.tx_type == "WITHDRAWAL":
            val = amt if amt > 0 else (qty * px * fx)
            cash_balance -= val
            net_deposits -= val
            continue
        if tx.tx_type == "DIVIDEND":
            val = amt if amt > 0 else (qty * px * fx)
            cash_balance += val
            dividend_income_total += val
            continue

        if not tx.instrument:
            continue

        inst = tx.instrument
        iid = inst.id
        if iid not in positions:
            positions[iid] = {
                "instrument": inst,
                "qty": 0.0,
                "cost_pool": 0.0,  # in portfolio base currency
                "lots": deque(),   # (qty, unit_cost_base)
                "realized_pnl": 0.0,
            }
        pos = positions[iid]

        if tx.tx_type == "BUY" and qty > 0:
            gross_base = qty * px * fx
            total_cost_base = gross_base + fees + taxes
            unit_cost_base = total_cost_base / qty
            pos["qty"] += qty
            pos["cost_pool"] += total_cost_base
            pos["lots"].append([qty, unit_cost_base])
            cash_balance -= total_cost_base

        elif tx.tx_type == "SELL" and qty > 0:
            sell_proceeds_base = (qty * px * fx) - fees - taxes
            sell_qty = min(qty, pos["qty"]) if pos["qty"] > 0 else qty
            cost_removed = 0.0

            if method == "FIFO":
                remaining = sell_qty
                while remaining > 1e-9 and pos["lots"]:
                    lot_qty, lot_cost = pos["lots"][0]
                    take = min(remaining, lot_qty)
                    cost_removed += take * lot_cost
                    if take >= lot_qty - 1e-9:
                        pos["lots"].popleft()
                    else:
                        pos["lots"][0][0] = lot_qty - take
                    remaining -= take
            else:
                avg_cost = (pos["cost_pool"] / pos["qty"]) if pos["qty"] > 0 else 0.0
                cost_removed = sell_qty * avg_cost

            pos["qty"] = max(0.0, pos["qty"] - sell_qty)
            pos["cost_pool"] = max(0.0, pos["cost_pool"] - cost_removed)
            realized = sell_proceeds_base - cost_removed
            pos["realized_pnl"] += realized
            realized_pnl_total += realized
            cash_balance += sell_proceeds_base

    holdings = []
    total_market_value = 0.0
    total_prev_market_value = 0.0
    total_cost_basis = 0.0
    total_unrealized = 0.0
    total_day_pnl = 0.0
    sector_exposure: dict[str, float] = {}
    currency_exposure: dict[str, float] = {}

    for iid, pos in positions.items():
        if pos["qty"] <= 1e-6:
            continue
        inst = pos["instrument"]
        quote = getattr(inst, "quote", None)
        curr_px_native = float(quote.price) if quote else 0.0
        prev_px_native = float(quote.previous_close) if quote else curr_px_native
        day_chg_native = curr_px_native - prev_px_native
        day_chg_pct = float(quote.change_pct) if quote else 0.0
        fx = _fx_factor(inst.currency, base_ccy, usd_inr)
        curr_px_base = curr_px_native * fx
        mkt_val = pos["qty"] * curr_px_base
        prev_mkt_val = pos["qty"] * prev_px_native * fx
        day_pnl_pos = mkt_val - prev_mkt_val
        cost_basis = pos["cost_pool"]
        avg_cost = cost_basis / pos["qty"] if pos["qty"] > 0 else 0.0
        unrealized = mkt_val - cost_basis
        unrealized_pct = (unrealized / cost_basis * 100.0) if cost_basis > 0 else 0.0

        total_market_value += mkt_val
        total_prev_market_value += prev_mkt_val
        total_cost_basis += cost_basis
        total_unrealized += unrealized
        total_day_pnl += day_pnl_pos

        spark = list(
            HistoricalPrice.objects.filter(instrument=inst, timeframe="1D")
            .order_by("-date")
            .values_list("close", flat=True)[:20]
        )
        spark.reverse()

        sector = inst.company.sector if inst.company else "Other"
        sector_exposure[sector] = sector_exposure.get(sector, 0.0) + mkt_val
        currency_exposure[inst.currency] = currency_exposure.get(inst.currency, 0.0) + mkt_val

        holdings.append(
            {
                "instrument_id": inst.id,
                "symbol": inst.symbol,
                "company_name": inst.company.name if inst.company else inst.display_name,
                "display_name": inst.display_name,
                "exchange": inst.exchange.code,
                "market_code": inst.exchange.market.code,
                "sector": sector,
                "native_currency": inst.currency,
                "quantity": round(pos["qty"], 4),
                "avg_cost_base": round(avg_cost, 2),
                "current_price_native": round(curr_px_native, 2),
                "previous_close_native": round(prev_px_native, 2),
                "day_change_native": round(day_chg_native, 2),
                "day_change_pct": round(day_chg_pct, 2),
                "day_pnl_base": round(day_pnl_pos, 2),
                "current_price_base": round(curr_px_base, 2),
                "cost_basis": round(cost_basis, 2),
                "market_value": round(mkt_val, 2),
                "unrealized_pnl": round(unrealized, 2),
                "unrealized_pnl_pct": round(unrealized_pct, 2),
                "realized_pnl": round(pos["realized_pnl"], 2),
                "sparkline": [round(float(c), 2) for c in spark],
            }
        )

    # Weights & HHI concentration
    hhi = 0.0
    for h in holdings:
        w = (h["market_value"] / total_market_value) if total_market_value > 0 else 0.0
        h["weight_pct"] = round(w * 100.0, 2)
        hhi += (w * 100.0) ** 2

    total_equity_value = total_market_value + cash_balance
    total_profit = total_unrealized + realized_pnl_total + dividend_income_total

    # Money-weighted return approximation relative to net invested capital
    capital_base = net_deposits if net_deposits > 0 else total_cost_basis
    total_return_pct = (total_profit / capital_base * 100.0) if capital_base > 0 else 0.0

    # Benchmark return over 60D for context
    bench_bars = list(
        HistoricalPrice.objects.filter(
            instrument__symbol=portfolio.benchmark_symbol, timeframe="1D"
        ).order_by("-date")[:60]
    )
    bench_ret_60d = None
    if len(bench_bars) >= 2:
        newest = float(bench_bars[0].close)
        oldest = float(bench_bars[-1].close)
        if oldest > 0:
            bench_ret_60d = round(((newest / oldest) - 1.0) * 100.0, 2)

    sector_list = [
        {
            "sector": k,
            "value": round(v, 2),
            "weight_pct": round((v / total_market_value) * 100.0, 2) if total_market_value > 0 else 0.0,
        }
        for k, v in sorted(sector_exposure.items(), key=lambda item: item[1], reverse=True)
    ]
    currency_list = [
        {
            "currency": k,
            "value": round(v, 2),
            "weight_pct": round((v / total_market_value) * 100.0, 2) if total_market_value > 0 else 0.0,
        }
        for k, v in sorted(currency_exposure.items(), key=lambda item: item[1], reverse=True)
    ]

    return {
        "portfolio_id": portfolio.id,
        "name": portfolio.name,
        "base_currency": base_ccy,
        "cost_basis_method": method,
        "cost_basis_note": (
            f"Positions use {method}. Tax rules vary by jurisdiction (e.g., FIFO vs specific lot); "
            "consult a qualified tax advisor for statutory filings."
        ),
        "usd_inr_rate": usd_inr,
        "cash_balance": round(cash_balance, 2),
        "net_deposits": round(net_deposits, 2),
        "total_cost_basis": round(total_cost_basis, 2),
        "total_market_value": round(total_market_value, 2),
        "total_portfolio_value_incl_cash": round(total_equity_value, 2),
        "day_pnl": round(total_day_pnl, 2),
        "day_pnl_pct": round((total_day_pnl / total_prev_market_value * 100.0), 2)
        if total_prev_market_value > 0
        else 0.0,
        "unrealized_pnl": round(total_unrealized, 2),
        "realized_pnl": round(realized_pnl_total, 2),
        "dividend_income": round(dividend_income_total, 2),
        "total_investment_gain": round(total_profit, 2),
        "total_return_pct": round(total_return_pct, 2),
        "benchmark_symbol": portfolio.benchmark_symbol,
        "benchmark_60d_return_pct": bench_ret_60d,
        "concentration_hhi": round(hhi, 1),
        "holdings": holdings,
        "sector_exposure": sector_list,
        "currency_exposure": currency_list,
    }


def calculate_profit_loss_scenario(payload: dict[str, Any]) -> dict[str, Any]:
    """Dynamic, transparent profit, loss, break-even, and scenario calculator."""
    market = (payload.get("market") or "IN").upper()
    currency = (payload.get("currency") or ("INR" if market == "IN" else "USD")).upper()
    purchase_price = float(payload["purchase_price"])
    if purchase_price <= 0:
        raise ValueError("purchase_price must be positive.")

    investment_amount = payload.get("investment_amount")
    quantity = payload.get("quantity")
    if investment_amount is not None and float(investment_amount) > 0:
        inv_amt = float(investment_amount)
        shares_affordable = inv_amt / purchase_price
        whole_shares = int(shares_affordable)
        qty_used = shares_affordable
    elif quantity is not None and float(quantity) > 0:
        qty_used = float(quantity)
        whole_shares = int(qty_used)
        inv_amt = qty_used * purchase_price
    else:
        raise ValueError("Provide a positive investment_amount or quantity.")

    expected_sale_price = payload.get("expected_sale_price")
    scenario_return_pct = payload.get("scenario_return_pct")
    if expected_sale_price is not None and str(expected_sale_price) != "":
        sale_price = float(expected_sale_price)
        price_change_pct = ((sale_price / purchase_price) - 1.0) * 100.0
    elif scenario_return_pct is not None and str(scenario_return_pct) != "":
        price_change_pct = float(scenario_return_pct)
        sale_price = purchase_price * (1.0 + price_change_pct / 100.0)
    else:
        price_change_pct = 5.0
        sale_price = purchase_price * 1.05

    brokerage_pct = float(payload.get("brokerage_pct", 0.05 if market == "IN" else 0.0))
    flat_fee = float(payload.get("flat_fee", 0.0))
    taxes_pct = float(payload.get("taxes_pct", 0.12 if market == "IN" else 0.02))
    holding_days = max(1, int(payload.get("holding_period_days", 180)))
    dividend_income = float(payload.get("dividend_income", 0.0))

    purchase_cost = qty_used * purchase_price
    gross_sale_value = qty_used * sale_price
    gross_pnl = gross_sale_value - purchase_cost

    buy_costs = purchase_cost * (brokerage_pct / 100.0) + flat_fee
    sell_costs = gross_sale_value * ((brokerage_pct + taxes_pct) / 100.0) + flat_fee
    total_tx_costs = buy_costs + sell_costs

    net_pnl_ex_div = gross_pnl - total_tx_costs
    net_pnl_incl_div = net_pnl_ex_div + dividend_income
    total_capital_outlay = purchase_cost + buy_costs

    roi_pct = (net_pnl_ex_div / total_capital_outlay * 100.0) if total_capital_outlay > 0 else 0.0
    div_inclusive_roi_pct = (
        (net_pnl_incl_div / total_capital_outlay * 100.0) if total_capital_outlay > 0 else 0.0
    )

    # Break-even price where gross_sale * (1 - sell_rate) - flat_fee == total_capital_outlay
    sell_rate = (brokerage_pct + taxes_pct) / 100.0
    denom = qty_used * max(1e-6, (1.0 - sell_rate))
    breakeven_price = (total_capital_outlay + flat_fee) / denom

    annualized_return_pct = None
    if holding_days >= 1 and total_capital_outlay > 0 and (1.0 + div_inclusive_roi_pct / 100.0) > 0:
        annualized_return_pct = (
            ((1.0 + div_inclusive_roi_pct / 100.0) ** (365.0 / holding_days)) - 1.0
        ) * 100.0

    def _build_case(label: str, ret_pct: float) -> dict[str, Any]:
        sp = purchase_price * (1.0 + ret_pct / 100.0)
        g_val = qty_used * sp
        g_pnl = g_val - purchase_cost
        s_cost = g_val * ((brokerage_pct + taxes_pct) / 100.0) + flat_fee
        n_pnl = g_pnl - (buy_costs + s_cost) + dividend_income
        return {
            "scenario": label,
            "price_change_pct": round(ret_pct, 2),
            "sale_price": round(sp, 2),
            "gross_pnl": round(g_pnl, 2),
            "estimated_costs": round(buy_costs + s_cost, 2),
            "net_pnl_incl_dividends": round(n_pnl, 2),
            "net_return_pct": round((n_pnl / total_capital_outlay) * 100.0, 2)
            if total_capital_outlay > 0
            else 0.0,
        }

    spread_mag = max(abs(price_change_pct), 5.0)
    scenarios = [
        _build_case("Worst Case", -spread_mag),
        _build_case("Base Case (Your Input)", price_change_pct),
        _build_case("Best Case", spread_mag * 2.0),
    ]

    return {
        "market": market,
        "currency": currency,
        "inputs": {
            "investment_amount": round(inv_amt, 2),
            "purchase_price": round(purchase_price, 4),
            "expected_sale_price": round(sale_price, 4),
            "price_change_pct": round(price_change_pct, 2),
            "holding_period_days": holding_days,
            "dividend_income": round(dividend_income, 2),
        },
        "results": {
            "shares_affordable_exact": round(shares_affordable if investment_amount else qty_used, 4),
            "whole_shares_affordable": whole_shares,
            "purchase_cost": round(purchase_cost, 2),
            "gross_sale_value": round(gross_sale_value, 2),
            "gross_profit_or_loss": round(gross_pnl, 2),
            "estimated_transaction_costs": round(total_tx_costs, 2),
            "net_profit_or_loss": round(net_pnl_ex_div, 2),
            "net_profit_or_loss_incl_dividends": round(net_pnl_incl_div, 2),
            "return_on_invested_capital_pct": round(roi_pct, 2),
            "dividend_inclusive_return_pct": round(div_inclusive_roi_pct, 2),
            "annualized_return_pct": round(annualized_return_pct, 2)
            if annualized_return_pct is not None
            else None,
            "break_even_selling_price": round(breakeven_price, 2),
        },
        "scenarios": scenarios,
        "tax_disclaimer": (
            "Brokerage, exchange charges, STT/stamp duty (India), or capital gains taxes are configurable ESTIMATES. "
            "Actual statutory charges depend on your broker, holding duration (STCG/LTCG), and tax bracket."
        ),
    }
