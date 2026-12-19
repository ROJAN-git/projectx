import pytest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth.models import User
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.companies.models import Company
from apps.forecasting.engine import generate_stock_forecast
from apps.fundamentals.models import FinancialStatement
from apps.fundamentals.ratios import compute_instrument_ratios
from apps.gold.service import convert_international_gold_to_inr, generate_weekly_gold_forecast
from apps.market_data.models import Exchange, Instrument, Market, QuoteSnapshot
from apps.market_data.providers.alpha_vantage import AlphaVantageProvider
from apps.market_data.providers.base import ProviderError
from apps.market_data.providers.registry import ProviderRegistry
from apps.portfolio.models import Portfolio, PortfolioTransaction
from apps.portfolio.services import calculate_profit_loss_scenario, compute_portfolio_summary
from apps.risk.metrics import compute_return_risk_metrics
from apps.technical_analysis.order_flow import calculate_order_book_imbalance


@pytest.fixture
def seeded_db(db):
    call_command("seed_demo_data")
    return True


def test_ratio_calculations_and_zero_negative_guards(seeded_db):
    tcs = Instrument.objects.get(exchange__code="NSE", symbol="TCS")
    res = compute_instrument_ratios(tcs)
    assert res["available"] is True
    rmap = {r["key"]: r for r in res["ratios"]}
    assert len(rmap) == 22
    assert rmap["pe_ratio"]["value"] > 0
    assert rmap["roe"]["value"] > 0
    assert rmap["gross_margin"]["value"] > 0
    assert rmap["dividend_yield"]["value"] > 0

    # Test negative earnings & zero equity explicit N/A handling
    m_in = Market.objects.get(code="IN")
    ex_nse = Exchange.objects.get(code="NSE")
    loss_co = Company.objects.create(
        name="Loss Corp", slug="loss-corp", sector="Industrials", country="India"
    )
    loss_inst = Instrument.objects.create(
        company=loss_co, exchange=ex_nse, symbol="LOSSCO", display_name="Loss Corp (NSE)", currency="INR"
    )
    QuoteSnapshot.objects.create(
        instrument=loss_inst,
        price=Decimal("100.00"),
        previous_close=Decimal("102.00"),
        change=Decimal("-2.00"),
        change_pct=Decimal("-1.96"),
        market_cap=Decimal("1000000.00"),
        as_of=datetime.now(timezone.utc),
    )
    FinancialStatement.objects.create(
        company=loss_co,
        period_type="ANNUAL",
        fiscal_label="FY2026",
        period_end_date=date(2026, 3, 31),
        currency="INR",
        revenue=Decimal("500000"),
        net_income=Decimal("-25000"),
        eps=Decimal("-2.5"),
        shareholders_equity=Decimal("0"),
        interest_expense=Decimal("0"),
    )
    loss_ratios = {r["key"]: r for r in compute_instrument_ratios(loss_inst)["ratios"]}
    assert loss_ratios["pe_ratio"]["display_value"] == "N/A"
    assert "Negative" in loss_ratios["pe_ratio"]["status"]
    assert loss_ratios["roe"]["display_value"] == "N/A"
    assert loss_ratios["pb_ratio"]["display_value"] == "N/A"
    assert loss_ratios["interest_coverage"]["display_value"] == "N/A"


def test_gold_conversion_and_weekly_forecast():
    conv = convert_international_gold_to_inr(
        intl_usd_per_oz=2600.0,
        usd_inr_rate=84.5,
        import_duty_pct=6.0,
        domestic_premium_pct=0.5,
        gst_pct=3.0,
    )
    expected_base = (2600.0 * 84.5) / 31.1034768
    assert abs(conv["step_breakdown_per_gram_inr"]["base_before_duty"] - expected_base) < 0.05
    assert conv["indicative_22k"]["per_10g_inr"] < conv["indicative_24k"]["per_10g_inr"]

    obs = [
        {
            "date": date(2026, 10, 1) + timedelta(days=i),
            "intl_spot_usd_per_oz": 2550 + i * 1.2,
            "usd_inr_rate": 84.2 + i * 0.005,
            "domestic_24k_per_10g_inr": 76000 + i * 40,
            "domestic_22k_per_10g_inr": (76000 + i * 40) * 22 / 24,
            "dxy_index": 105.0,
            "us_10y_yield_pct": 4.25,
        }
        for i in range(45)
    ]
    fc = generate_weekly_gold_forecast(obs, purity="24K")
    assert fc["sufficient_evidence"] is True
    probs = fc["probabilities"]
    assert round(probs["bullish_pct"] + probs["neutral_pct"] + probs["bearish_pct"], 1) == 100.0


def test_profit_loss_calculator_exact_example():
    # ₹10,000 invested and hypothetical +5% price rise -> gross gain ₹500 (not ₹5)
    pos_res = calculate_profit_loss_scenario(
        {
            "market": "IN",
            "currency": "INR",
            "investment_amount": 10000,
            "purchase_price": 100,
            "scenario_return_pct": 5,
            "brokerage_pct": 0.1,
            "taxes_pct": 0.1,
            "holding_period_days": 90,
        }
    )
    assert pos_res["results"]["shares_affordable_exact"] == 100.0
    assert pos_res["results"]["gross_profit_or_loss"] == 500.0
    assert pos_res["results"]["break_even_selling_price"] > 100.0

    neg_res = calculate_profit_loss_scenario(
        {
            "market": "IN",
            "currency": "INR",
            "investment_amount": 10000,
            "purchase_price": 100,
            "scenario_return_pct": -5,
        }
    )
    assert neg_res["results"]["gross_profit_or_loss"] == -500.0


def test_portfolio_cost_basis_and_realized_pnl(seeded_db):
    user = User.objects.create_user(username="fifo_tester", password="Password123!")
    tcs = Instrument.objects.get(exchange__code="NSE", symbol="TCS")
    port = Portfolio.objects.create(
        user=user, name="FIFO Test", base_currency="INR", cost_basis_method="FIFO"
    )
    PortfolioTransaction.objects.create(
        portfolio=port, tx_type="DEPOSIT", tx_date=date(2026, 1, 1), amount=Decimal("100000"), currency="INR"
    )
    PortfolioTransaction.objects.create(
        portfolio=port, instrument=tcs, tx_type="BUY", tx_date=date(2026, 1, 2),
        quantity=Decimal("10"), price=Decimal("3800"), fees=Decimal("0"), taxes=Decimal("0"), currency="INR"
    )
    PortfolioTransaction.objects.create(
        portfolio=port, instrument=tcs, tx_type="BUY", tx_date=date(2026, 1, 5),
        quantity=Decimal("10"), price=Decimal("4000"), fees=Decimal("0"), taxes=Decimal("0"), currency="INR"
    )
    PortfolioTransaction.objects.create(
        portfolio=port, instrument=tcs, tx_type="SELL", tx_date=date(2026, 1, 10),
        quantity=Decimal("10"), price=Decimal("4100"), fees=Decimal("0"), taxes=Decimal("0"), currency="INR"
    )
    summary = compute_portfolio_summary(port)
    # FIFO sells the 10 @ 3800 lot -> realized gain = 10 * (4100 - 3800) = 3000
    assert summary["realized_pnl"] == 3000.0
    assert summary["holdings"][0]["quantity"] == 10.0
    assert summary["holdings"][0]["avg_cost_base"] == 4000.0


def test_risk_metrics_and_insufficient_data_guard():
    too_short = [{"date": date(2026, 1, 1) + timedelta(days=i), "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1000} for i in range(10)]
    res_short = compute_return_risk_metrics(too_short)
    assert res_short["available"] is False

    bars = [
        {
            "date": date(2026, 1, 1) + timedelta(days=i),
            "open": 100 + i * 0.5,
            "high": 102 + i * 0.5,
            "low": 98 + i * 0.5,
            "close": 100 + i * 0.5 + ((-1) ** i) * 1.2,
            "volume": 50000,
        }
        for i in range(60)
    ]
    res = compute_return_risk_metrics(bars)
    assert res["available"] is True
    assert res["annualized_volatility_pct"] > 0
    assert res["max_drawdown_pct"] <= 0
    assert res["var_95_1d_pct"] < 0


def test_forecast_probabilities_and_insufficient_data_guard():
    short_bars = [{"date": date(2026, 1, 1) + timedelta(days=i), "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1000} for i in range(30)]
    res_short = generate_stock_forecast(short_bars, horizon_days=5)
    assert res_short["sufficient_evidence"] is False
    assert "Insufficient evidence" in res_short["message"]

    long_bars = [
        {
            "date": date(2025, 1, 1) + timedelta(days=i),
            "open": 100 + i * 0.2,
            "high": 101 + i * 0.2,
            "low": 99 + i * 0.2,
            "close": 100 + i * 0.2 + ((i % 5) - 2) * 0.6,
            "volume": 100000 + i * 50,
        }
        for i in range(180)
    ]
    fc = generate_stock_forecast(long_bars, horizon_days=5, near_flat_threshold_pct=0.75)
    assert fc["sufficient_evidence"] is True
    assert fc["trend_label"] in {
        "Potential upward trend",
        "Potential downward trend",
        "Mixed signals",
    }
    probs = fc["probabilities"]
    assert probs["sum_pct"] == 100.0
    assert fc["walk_forward_performance"]["folds_evaluated"] >= 5
    assert "naive_baseline_mae_pct" in fc["walk_forward_performance"]


def test_order_book_imbalance_edge_cases():
    assert calculate_order_book_imbalance(None, 100)["imbalance"] is None
    assert calculate_order_book_imbalance(0, 0)["imbalance"] is None
    ok = calculate_order_book_imbalance(600, 400)
    assert ok["imbalance"] == 0.2


def test_provider_failure_falls_back_cleanly(seeded_db):
    with patch("apps.market_data.providers.alpha_vantage.requests.get", side_effect=RuntimeError("Network down")):
        av = AlphaVantageProvider(api_key="dummy-key")
        with pytest.raises(ProviderError):
            av.get_latest_quote("AAPL", "NASDAQ")

    registry = ProviderRegistry()
    quote = registry.get_quote("AAPL", "NASDAQ")
    assert quote.is_demo_data is True
    assert float(quote.price) > 0


def test_api_permissions_and_endpoints(seeded_db):
    user_a = User.objects.create_user(username="owner_a", password="Password123!")
    user_b = User.objects.create_user(username="intruder_b", password="Password123!")
    port_a = Portfolio.objects.create(user=user_a, name="User A Private", base_currency="INR")

    client = APIClient()
    # Unauthenticated access to portfolio -> 401
    assert client.get(f"/api/v1/portfolio/{port_a.id}/").status_code == 401

    # Authenticated as User B -> 403 Forbidden
    client.force_authenticate(user=user_b)
    assert client.get(f"/api/v1/portfolio/{port_a.id}/").status_code == 403
    assert client.delete(f"/api/v1/portfolio/{port_a.id}/").status_code == 403

    # Authenticated as User A -> 200 OK
    client.force_authenticate(user=user_a)
    assert client.get(f"/api/v1/portfolio/{port_a.id}/").status_code == 200

    # Verify public market & analysis endpoints
    assert client.get("/api/v1/health/").status_code == 200
    dash = client.get("/api/v1/dashboard/overview/")
    assert dash.status_code == 200
    assert dash.data["demo_mode"] is True

    in_stocks = client.get("/api/v1/markets/india/stocks/")
    assert in_stocks.status_code == 200
    symbols = {(s["exchange_code"], s["symbol"]) for s in in_stocks.data["results"]}
    # NSE and BSE listings remain separate
    assert ("NSE", "RELIANCE") in symbols
    assert ("BSE", "500325") in symbols

    us_stocks = client.get("/api/v1/markets/us/stocks/")
    assert us_stocks.status_code == 200
    assert us_stocks.data["currency"] == "USD"

    tcs_id = Instrument.objects.get(exchange__code="NSE", symbol="TCS").id
    aapl_id = Instrument.objects.get(exchange__code="NASDAQ", symbol="AAPL").id
    cmp_res = client.post(
        "/api/v1/analysis/compare/",
        {"instrument_ids": [tcs_id, aapl_id], "normalize_currency": "INR"},
        format="json",
    )
    assert cmp_res.status_code == 200
    assert cmp_res.data["cross_sector_warning"] is False or cmp_res.data["count"] == 2

    # Batch real-time quotes endpoint & demo simulation labeling
    batch_res = client.get(f"/api/v1/quotes/batch/?ids={tcs_id},{aapl_id}&simulate_tick=1")
    assert batch_res.status_code == 200
    assert batch_res.data["count"] == 2
    tick = batch_res.data["updates"][0]
    assert tick["type"] == "price_update"
    assert tick["data_mode"] == "demo_simulated"
    assert "observed_at" in tick and "received_at" in tick

    # Screener ratio filtering
    scr_res = client.get("/api/v1/instruments/?instrument_type=EQUITY&include_ratios=1&min_roe=10")
    assert scr_res.status_code == 200
    assert scr_res.data["count"] >= 1

    # Compare-prices normalized return series endpoint
    cmp_px = client.get(f"/api/v1/instruments/compare-prices/?ids={tcs_id},{aapl_id}&days=30")
    assert cmp_px.status_code == 200
    assert len(cmp_px.data["instruments"]) == 2
    assert len(cmp_px.data["series"]) > 0

    # Dashboard layout persistence
    patch_res = client.patch(
        "/api/v1/auth/me/",
        {"dashboard_layout": {"hidden": ["gold"], "order": ["movers", "portfolio"]}},
        format="json",
    )
    assert patch_res.status_code == 200
    assert patch_res.data["dashboard_layout"]["hidden"] == ["gold"]
