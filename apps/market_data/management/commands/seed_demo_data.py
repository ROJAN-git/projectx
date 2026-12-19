from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import math
import random
from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import UserProfile
from apps.companies.models import Company
from apps.forecasting.engine import generate_stock_forecast
from apps.forecasting.models import ForecastEvaluation, ForecastRecord
from apps.fundamentals.models import FinancialStatement
from apps.gold.models import GoldObservation
from apps.market_data.models import (
    CorporateAction,
    CurrencyRate,
    Exchange,
    HistoricalPrice,
    Instrument,
    Market,
    ProviderConfig,
    QuoteSnapshot,
)
from apps.news.analyzer import canonical_article_hash, classify_article_sentiment
from apps.news.models import ArticleInstrumentLink, NewsArticle, SentimentAnalysis
from apps.notifications.models import AlertRule
from apps.portfolio.models import Portfolio, PortfolioTransaction
from apps.watchlists.models import Watchlist, WatchlistItem


class Command(BaseCommand):
    help = "Seed deterministic, clearly labeled demo market, fundamental, gold, news, and portfolio data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Clear existing market data before seeding.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options.get("reset"):
            HistoricalPrice.objects.all().delete()
            QuoteSnapshot.objects.all().delete()
            Instrument.objects.all().delete()
            Company.objects.all().delete()
            GoldObservation.objects.all().delete()
            NewsArticle.objects.all().delete()

        rng = random.Random(42)
        now = datetime(2026, 12, 14, 15, 30, tzinfo=timezone.utc)
        end_date = date(2026, 12, 14)

        # 1. Markets & Exchanges
        m_in, _ = Market.objects.get_or_create(
            code="IN",
            defaults={
                "name": "India",
                "default_currency": "INR",
                "timezone": "Asia/Kolkata",
            },
        )
        m_us, _ = Market.objects.get_or_create(
            code="US",
            defaults={
                "name": "United States",
                "default_currency": "USD",
                "timezone": "America/New_York",
            },
        )

        ex_nse, _ = Exchange.objects.get_or_create(
            code="NSE",
            defaults={
                "market": m_in,
                "name": "National Stock Exchange of India",
                "country": "India",
                "currency": "INR",
                "timezone": "Asia/Kolkata",
                "open_time_local": "09:15",
                "close_time_local": "15:30",
            },
        )
        ex_bse, _ = Exchange.objects.get_or_create(
            code="BSE",
            defaults={
                "market": m_in,
                "name": "BSE Limited",
                "country": "India",
                "currency": "INR",
                "timezone": "Asia/Kolkata",
                "open_time_local": "09:15",
                "close_time_local": "15:30",
            },
        )
        ex_nasdaq, _ = Exchange.objects.get_or_create(
            code="NASDAQ",
            defaults={
                "market": m_us,
                "name": "Nasdaq Stock Market",
                "country": "United States",
                "currency": "USD",
                "timezone": "America/New_York",
                "open_time_local": "09:30",
                "close_time_local": "16:00",
            },
        )
        ex_nyse, _ = Exchange.objects.get_or_create(
            code="NYSE",
            defaults={
                "market": m_us,
                "name": "New York Stock Exchange",
                "country": "United States",
                "currency": "USD",
                "timezone": "America/New_York",
                "open_time_local": "09:30",
                "close_time_local": "16:00",
            },
        )

        # 2. FX Rate
        CurrencyRate.objects.update_or_create(
            base_currency="USD",
            quote_currency="INR",
            as_of=now,
            defaults={
                "rate": Decimal("84.6500"),
                "change": Decimal("0.1400"),
                "change_pct": Decimal("0.1657"),
                "source": "Demo FX Reference Feed",
                "is_demo_data": True,
            },
        )

        # 3. Companies + Multi-exchange Instruments + Fundamentals
        companies_spec = [
            {
                "slug": "reliance-industries",
                "name": "Reliance Industries Limited",
                "isin": "INE002A01018",
                "country": "India",
                "sector": "Energy & Conglomerates",
                "industry": "Integrated Oil, Telecom & Retail",
                "currency": "INR",
                "hq": "Mumbai, India",
                "desc": "India's largest private-sector conglomerate spanning energy refining, Jio telecom, and retail.",
                "shares": 6765000000,
                "listings": [(ex_nse, "RELIANCE", 2945.0), (ex_bse, "500325", 2944.2)],
                "annual_base": {
                    "rev": 9100000e6, "gp": 2850000e6, "ebit": 1150000e6, "ebitda": 1620000e6,
                    "int": 230000e6, "ni": 710000e6, "eps": 104.95, "fwd_eps": 116.5, "growth": 11.2,
                    "assets": 17200000e6, "ca": 4400000e6, "inv": 1450000e6, "cash": 980000e6,
                    "liab": 9100000e6, "cl": 3350000e6, "debt": 3250000e6, "eq": 8100000e6,
                    "ocf": 1480000e6, "capex": 920000e6, "fcf": 560000e6, "div": 68000e6, "dps": 10.0,
                },
            },
            {
                "slug": "tata-consultancy-services",
                "name": "Tata Consultancy Services Limited",
                "isin": "INE467B01029",
                "country": "India",
                "sector": "Information Technology",
                "industry": "IT Consulting & Software Services",
                "currency": "INR",
                "hq": "Mumbai, India",
                "desc": "Global IT services, consulting, and enterprise digital transformation leader.",
                "shares": 3618000000,
                "listings": [(ex_nse, "TCS", 4185.0), (ex_bse, "532540", 4183.5)],
                "annual_base": {
                    "rev": 2480000e6, "gp": 1050000e6, "ebit": 615000e6, "ebitda": 670000e6,
                    "int": 7800e6, "ni": 472000e6, "eps": 130.45, "fwd_eps": 143.0, "growth": 9.8,
                    "assets": 1490000e6, "ca": 1090000e6, "inv": 1200e6, "cash": 420000e6,
                    "liab": 540000e6, "cl": 430000e6, "debt": 81000e6, "eq": 950000e6,
                    "ocf": 495000e6, "capex": 29000e6, "fcf": 466000e6, "div": 265000e6, "dps": 73.0,
                },
            },
            {
                "slug": "hdfc-bank",
                "name": "HDFC Bank Limited",
                "isin": "INE040A01034",
                "country": "India",
                "sector": "Financial Services",
                "industry": "Private Sector Banking",
                "currency": "INR",
                "hq": "Mumbai, India",
                "desc": "India's largest private-sector bank by assets and retail deposit franchise.",
                "shares": 7610000000,
                "listings": [(ex_nse, "HDFCBANK", 1765.0)],
                "annual_base": {
                    "rev": 2980000e6, "gp": 1950000e6, "ebit": 860000e6, "ebitda": 890000e6,
                    "int": 1150000e6, "ni": 640000e6, "eps": 84.10, "fwd_eps": 94.5, "growth": 12.4,
                    "assets": 36200000e6, "ca": 11000000e6, "inv": 0, "cash": 2100000e6,
                    "liab": 31600000e6, "cl": 8900000e6, "debt": 6100000e6, "eq": 4600000e6,
                    "ocf": 520000e6, "capex": 35000e6, "fcf": 485000e6, "div": 148000e6, "dps": 19.5,
                },
            },
            {
                "slug": "infosys",
                "name": "Infosys Limited",
                "isin": "INE009A01021",
                "country": "India",
                "sector": "Information Technology",
                "industry": "IT Consulting & Digital Services",
                "currency": "INR",
                "hq": "Bengaluru, India",
                "desc": "Multinational IT consulting and cloud/AI transformation provider.",
                "shares": 4150000000,
                "listings": [(ex_nse, "INFY", 1892.0)],
                "annual_base": {
                    "rev": 1580000e6, "gp": 495000e6, "ebit": 330000e6, "ebitda": 378000e6,
                    "int": 4600e6, "ni": 266000e6, "eps": 64.10, "fwd_eps": 71.2, "growth": 10.5,
                    "assets": 1390000e6, "ca": 890000e6, "inv": 0, "cash": 285000e6,
                    "liab": 490000e6, "cl": 375000e6, "debt": 84000e6, "eq": 900000e6,
                    "ocf": 282000e6, "capex": 25000e6, "fcf": 257000e6, "div": 158000e6, "dps": 38.0,
                },
            },
            {
                "slug": "icici-bank",
                "name": "ICICI Bank Limited",
                "isin": "INE090A01021",
                "country": "India",
                "sector": "Financial Services",
                "industry": "Private Sector Banking",
                "currency": "INR",
                "hq": "Mumbai, India",
                "desc": "Leading Indian private-sector bank with strong retail and corporate credit growth.",
                "shares": 7035000000,
                "listings": [(ex_nse, "ICICIBANK", 1312.0)],
                "annual_base": {
                    "rev": 1820000e6, "gp": 1240000e6, "ebit": 595000e6, "ebitda": 618000e6,
                    "int": 680000e6, "ni": 442000e6, "eps": 62.82, "fwd_eps": 70.0, "growth": 13.8,
                    "assets": 19200000e6, "ca": 6200000e6, "inv": 0, "cash": 1450000e6,
                    "liab": 16600000e6, "cl": 5100000e6, "debt": 1950000e6, "eq": 2600000e6,
                    "ocf": 410000e6, "capex": 24000e6, "fcf": 386000e6, "div": 70000e6, "dps": 10.0,
                },
            },
            {
                "slug": "sun-pharma",
                "name": "Sun Pharmaceutical Industries Limited",
                "isin": "INE044A01036",
                "country": "India",
                "sector": "Healthcare",
                "industry": "Specialty & Generic Pharmaceuticals",
                "currency": "INR",
                "hq": "Mumbai, India",
                "desc": "Largest Indian pharmaceutical company with global specialty dermatology and oncology franchise.",
                "shares": 2399000000,
                "listings": [(ex_nse, "SUNPHARMA", 1845.0)],
                "annual_base": {
                    "rev": 510000e6, "gp": 392000e6, "ebit": 128000e6, "ebitda": 152000e6,
                    "int": 2900e6, "ni": 104000e6, "eps": 43.35, "fwd_eps": 49.0, "growth": 13.1,
                    "assets": 865000e6, "ca": 440000e6, "inv": 98000e6, "cash": 165000e6,
                    "liab": 215000e6, "cl": 155000e6, "debt": 31000e6, "eq": 650000e6,
                    "ocf": 122000e6, "capex": 24000e6, "fcf": 98000e6, "div": 32400e6, "dps": 13.5,
                },
            },
            {
                "slug": "apple-inc",
                "name": "Apple Inc.",
                "isin": "US0378331005",
                "country": "United States",
                "sector": "Information Technology",
                "industry": "Consumer Hardware & Services",
                "currency": "USD",
                "hq": "Cupertino, CA, USA",
                "desc": "Global leader in consumer devices, operating systems, and digital ecosystem services.",
                "shares": 15200000000,
                "listings": [(ex_nasdaq, "AAPL", 232.5)],
                "annual_base": {
                    "rev": 398000e6, "gp": 184000e6, "ebit": 124500e6, "ebitda": 136000e6,
                    "int": 3800e6, "ni": 102000e6, "eps": 6.71, "fwd_eps": 7.45, "growth": 10.4,
                    "assets": 365000e6, "ca": 152000e6, "inv": 7200e6, "cash": 65000e6,
                    "liab": 302000e6, "cl": 168000e6, "debt": 106000e6, "eq": 63000e6,
                    "ocf": 118000e6, "capex": 9800e6, "fcf": 108200e6, "div": 15200e6, "dps": 1.00,
                },
            },
            {
                "slug": "microsoft-corp",
                "name": "Microsoft Corporation",
                "isin": "US5949181045",
                "country": "United States",
                "sector": "Information Technology",
                "industry": "Enterprise Cloud & Software",
                "currency": "USD",
                "hq": "Redmond, WA, USA",
                "desc": "Enterprise software, Azure cloud infrastructure, and AI productivity platform leader.",
                "shares": 7430000000,
                "listings": [(ex_nasdaq, "MSFT", 442.8)],
                "annual_base": {
                    "rev": 254000e6, "gp": 176500e6, "ebit": 114000e6, "ebitda": 134000e6,
                    "int": 2900e6, "ni": 92500e6, "eps": 12.45, "fwd_eps": 14.1, "growth": 13.6,
                    "assets": 512000e6, "ca": 162000e6, "inv": 1300e6, "cash": 78000e6,
                    "liab": 238000e6, "cl": 125000e6, "debt": 72000e6, "eq": 274000e6,
                    "ocf": 122000e6, "capex": 48000e6, "fcf": 74000e6, "div": 23000e6, "dps": 3.10,
                },
            },
            {
                "slug": "nvidia-corp",
                "name": "NVIDIA Corporation",
                "isin": "US67066G1040",
                "country": "United States",
                "sector": "Information Technology",
                "industry": "Semiconductors & AI Compute",
                "currency": "USD",
                "hq": "Santa Clara, CA, USA",
                "desc": "Accelerated computing GPUs and AI data-center networking systems.",
                "shares": 24500000000,
                "listings": [(ex_nasdaq, "NVDA", 138.4)],
                "annual_base": {
                    "rev": 128000e6, "gp": 96000e6, "ebit": 81500e6, "ebitda": 84500e6,
                    "int": 260e6, "ni": 71000e6, "eps": 2.90, "fwd_eps": 3.85, "growth": 28.0,
                    "assets": 105000e6, "ca": 72000e6, "inv": 7800e6, "cash": 38500e6,
                    "liab": 32000e6, "cl": 16500e6, "debt": 9800e6, "eq": 73000e6,
                    "ocf": 64000e6, "capex": 3200e6, "fcf": 60800e6, "div": 980e6, "dps": 0.04,
                },
            },
            {
                "slug": "jpmorgan-chase",
                "name": "JPMorgan Chase & Co.",
                "isin": "US46625H1005",
                "country": "United States",
                "sector": "Financial Services",
                "industry": "Global Diversified Banking",
                "currency": "USD",
                "hq": "New York, NY, USA",
                "desc": "Largest US banking institution across consumer banking, investment banking, and asset management.",
                "shares": 2840000000,
                "listings": [(ex_nyse, "JPM", 238.6)],
                "annual_base": {
                    "rev": 174000e6, "gp": 148000e6, "ebit": 71000e6, "ebitda": 74500e6,
                    "int": 46000e6, "ni": 54500e6, "eps": 19.19, "fwd_eps": 20.4, "growth": 7.2,
                    "assets": 4150000e6, "ca": 1250000e6, "inv": 0, "cash": 490000e6,
                    "liab": 3805000e6, "cl": 1100000e6, "debt": 410000e6, "eq": 345000e6,
                    "ocf": 62000e6, "capex": 4200e6, "fcf": 57800e6, "div": 14200e6, "dps": 5.00,
                },
            },
            {
                "slug": "exxon-mobil",
                "name": "Exxon Mobil Corporation",
                "isin": "US30231G1022",
                "country": "United States",
                "sector": "Energy & Conglomerates",
                "industry": "Integrated Oil & Gas",
                "currency": "USD",
                "hq": "Spring, TX, USA",
                "desc": "Integrated global energy producer across upstream, refining, and chemical products.",
                "shares": 4380000000,
                "listings": [(ex_nyse, "XOM", 116.2)],
                "annual_base": {
                    "rev": 345000e6, "gp": 112000e6, "ebit": 48500e6, "ebitda": 71000e6,
                    "int": 950e6, "ni": 34800e6, "eps": 7.95, "fwd_eps": 8.40, "growth": 5.6,
                    "assets": 452000e6, "ca": 98000e6, "inv": 24000e6, "cash": 27000e6,
                    "liab": 184000e6, "cl": 72000e6, "debt": 42000e6, "eq": 268000e6,
                    "ocf": 55000e6, "capex": 25500e6, "fcf": 29500e6, "div": 16800e6, "dps": 3.84,
                },
            },
        ]

        created_instruments: dict[str, Instrument] = {}

        # Helper to generate deterministic 260-day OHLCV series ending near target_price
        def seed_bars_and_quote(inst: Instrument, target_price: float, vol_base: int, has_ob: bool, drift: float = 0.0005, sigma: float = 0.013):
            # Walk backward or generate forward and rescale to hit realistic latest price
            n = 260
            closes = [100.0]
            for _ in range(n - 1):
                r = drift + rng.gauss(0, sigma)
                closes.append(max(5.0, closes[-1] * (1.0 + r)))
            scale = target_price / closes[-1]
            closes = [c * scale for c in closes]

            trading_days: list[date] = []
            d = end_date
            while len(trading_days) < n:
                if d.weekday() < 5:
                    trading_days.append(d)
                d -= timedelta(days=1)
            trading_days.reverse()

            bars_objs = []
            for idx, td in enumerate(trading_days):
                c = closes[idx]
                prev_c = closes[idx - 1] if idx > 0 else c * (1.0 - rng.uniform(-0.005, 0.005))
                o = prev_c * (1.0 + rng.gauss(0, sigma * 0.28))
                hi = max(o, c) * (1.0 + abs(rng.gauss(0, sigma * 0.45)))
                lo = min(o, c) * (1.0 - abs(rng.gauss(0, sigma * 0.45)))
                v = int(vol_base * rng.uniform(0.65, 1.65))
                deliv_vol = int(v * rng.uniform(0.38, 0.68)) if inst.exchange.code in {"NSE", "BSE"} else None
                deliv_pct = round((deliv_vol / v) * 100, 2) if deliv_vol else None
                bars_objs.append(
                    HistoricalPrice(
                        instrument=inst,
                        date=td,
                        timeframe="1D",
                        open=Decimal(f"{o:.4f}"),
                        high=Decimal(f"{hi:.4f}"),
                        low=Decimal(f"{lo:.4f}"),
                        close=Decimal(f"{c:.4f}"),
                        adjusted_close=Decimal(f"{c:.4f}"),
                        volume=v,
                        delivery_volume=deliv_vol,
                        delivery_pct=Decimal(f"{deliv_pct:.2f}") if deliv_pct else None,
                        source="Demo Historical Feed",
                        is_demo_data=True,
                    )
                )
            HistoricalPrice.objects.filter(instrument=inst, timeframe="1D").delete()
            HistoricalPrice.objects.bulk_create(bars_objs)

            last_bar = bars_objs[-1]
            prev_bar = bars_objs[-2]
            px = float(last_bar.close)
            prev_px = float(prev_bar.close)
            chg = px - prev_px
            chg_pct = (chg / prev_px) * 100.0 if prev_px > 0 else 0.0
            hi52 = max(float(b.high) for b in bars_objs[-252:])
            lo52 = min(float(b.low) for b in bars_objs[-252:])
            avg_v = int(sum(b.volume for b in bars_objs[-30:]) / 30)
            mkt_cap = px * inst.shares_outstanding if inst.shares_outstanding else None

            ob_levels = []
            bid_p = ask_p = bid_q = ask_q = None
            if has_ob:
                tick = 0.05 if inst.currency == "INR" else 0.01
                bid_p = Decimal(f"{px - tick:.4f}")
                ask_p = Decimal(f"{px + tick:.4f}")
                bid_q = rng.randint(450, 4200)
                ask_q = rng.randint(400, 3900)
                for lvl in range(1, 6):
                    ob_levels.append(
                        {
                            "level": lvl,
                            "bid_price": round(px - lvl * tick, 2),
                            "bid_qty": rng.randint(250, 3500),
                            "ask_price": round(px + lvl * tick, 2),
                            "ask_qty": rng.randint(250, 3500),
                        }
                    )

            QuoteSnapshot.objects.update_or_create(
                instrument=inst,
                defaults={
                    "price": Decimal(f"{px:.4f}"),
                    "previous_close": Decimal(f"{prev_px:.4f}"),
                    "change": Decimal(f"{chg:.4f}"),
                    "change_pct": Decimal(f"{chg_pct:.4f}"),
                    "open_price": last_bar.open,
                    "day_high": last_bar.high,
                    "day_low": last_bar.low,
                    "week_52_high": Decimal(f"{hi52:.4f}"),
                    "week_52_low": Decimal(f"{lo52:.4f}"),
                    "volume": last_bar.volume,
                    "avg_volume_30d": avg_v,
                    "market_cap": Decimal(f"{mkt_cap:.2f}") if mkt_cap else None,
                    "bid_price": bid_p,
                    "ask_price": ask_p,
                    "bid_qty": bid_q,
                    "ask_qty": ask_q,
                    "order_book_levels": ob_levels,
                    "order_book_available": has_ob,
                    "session_status": "DEMO_SNAPSHOT",
                    "source": "Demo Market Feed",
                    "is_delayed": True,
                    "is_demo_data": True,
                    "as_of": now,
                },
            )

        # Indices & ETFs
        indices_spec = [
            (ex_nse, "NIFTY50", "Nifty 50 Index", "INDEX", "INR", 24685.4, 0.0004, 0.0085),
            (ex_bse, "SENSEX", "BSE Sensex 30", "INDEX", "INR", 81490.2, 0.0004, 0.0085),
            (ex_nse, "NIFTYBANK", "Nifty Bank Index", "INDEX", "INR", 52840.5, 0.0003, 0.0105),
            (ex_nse, "NIFTYIT", "Nifty IT Index", "INDEX", "INR", 44120.8, 0.0005, 0.0110),
            (ex_nyse, "SP500", "S&P 500 Index", "INDEX", "USD", 6042.3, 0.0005, 0.0080),
            (ex_nasdaq, "IXIC", "Nasdaq Composite", "INDEX", "USD", 19865.7, 0.0006, 0.0110),
            (ex_nyse, "DJI", "Dow Jones Industrial Average", "INDEX", "USD", 44110.2, 0.0003, 0.0075),
            (ex_nyse, "SPY", "SPDR S&P 500 ETF Trust", "ETF", "USD", 603.4, 0.0005, 0.0080),
            (ex_nasdaq, "QQQ", "Invesco QQQ Trust ETF", "ETF", "USD", 526.8, 0.0006, 0.0110),
        ]
        for ex, sym, dname, itype, ccy, px, dr, sg in indices_spec:
            inst, _ = Instrument.objects.update_or_create(
                exchange=ex,
                symbol=sym,
                defaults={
                    "display_name": dname,
                    "instrument_type": itype,
                    "currency": ccy,
                    "data_source": "Demo Index Feed",
                    "is_demo_data": True,
                },
            )
            seed_bars_and_quote(inst, px, vol_base=12_000_000, has_ob=False, drift=dr, sigma=sg)
            created_instruments[f"{ex.code}:{sym}"] = inst

        for idx_c, spec in enumerate(companies_spec):
            comp, _ = Company.objects.update_or_create(
                slug=spec["slug"],
                defaults={
                    "name": spec["name"],
                    "isin": spec["isin"],
                    "country": spec["country"],
                    "sector": spec["sector"],
                    "industry": spec["industry"],
                    "description": spec["desc"],
                    "headquarters": spec["hq"],
                    "reporting_currency": spec["currency"],
                },
            )

            # Seed 3 Annual + 2 Quarterly statements (separated)
            b = spec["annual_base"]
            for yr_idx, (label, end_dt, mult) in enumerate(
                [
                    ("FY2024", date(2024, 3, 31), 0.84),
                    ("FY2025", date(2025, 3, 31), 0.92),
                    ("FY2026", date(2026, 3, 31), 1.00),
                ]
            ):
                FinancialStatement.objects.update_or_create(
                    company=comp,
                    period_type="ANNUAL",
                    fiscal_label=label,
                    defaults={
                        "period_end_date": end_dt,
                        "currency": spec["currency"],
                        "unit": "Raw Currency (displayed in Millions/Crores)",
                        "revenue": Decimal(f"{b['rev'] * mult:.2f}"),
                        "cost_of_revenue": Decimal(f"{(b['rev'] - b['gp']) * mult:.2f}"),
                        "gross_profit": Decimal(f"{b['gp'] * mult:.2f}"),
                        "operating_income": Decimal(f"{b['ebit'] * mult:.2f}"),
                        "ebitda": Decimal(f"{b['ebitda'] * mult:.2f}"),
                        "interest_expense": Decimal(f"{b['int']:.2f}"),
                        "net_income": Decimal(f"{b['ni'] * mult:.2f}"),
                        "eps": Decimal(f"{b['eps'] * mult:.4f}"),
                        "diluted_eps": Decimal(f"{b['eps'] * mult * 0.99:.4f}"),
                        "forward_eps_estimate": Decimal(f"{b['fwd_eps']:.4f}"),
                        "expected_earnings_growth_pct": Decimal(f"{b['growth']:.2f}"),
                        "total_assets": Decimal(f"{b['assets'] * (0.92 + 0.04 * yr_idx):.2f}"),
                        "current_assets": Decimal(f"{b['ca'] * (0.92 + 0.04 * yr_idx):.2f}"),
                        "inventory": Decimal(f"{b['inv']:.2f}"),
                        "cash_and_equivalents": Decimal(f"{b['cash'] * (0.9 + 0.05 * yr_idx):.2f}"),
                        "total_liabilities": Decimal(f"{b['liab']:.2f}"),
                        "current_liabilities": Decimal(f"{b['cl']:.2f}"),
                        "total_debt": Decimal(f"{b['debt']:.2f}"),
                        "shareholders_equity": Decimal(f"{b['eq'] * (0.9 + 0.05 * yr_idx):.2f}"),
                        "operating_cash_flow": Decimal(f"{b['ocf'] * mult:.2f}"),
                        "capital_expenditure": Decimal(f"{b['capex']:.2f}"),
                        "free_cash_flow": Decimal(f"{b['fcf'] * mult:.2f}"),
                        "dividends_paid": Decimal(f"{b['div'] * mult:.2f}"),
                        "dividend_per_share": Decimal(f"{b['dps'] * mult:.4f}"),
                        "source": "Demo Financial Statements",
                        "is_demo_data": True,
                    },
                )

            for q_label, q_dt, q_mult in [
                ("Q1 FY27", date(2026, 6, 30), 0.255),
                ("Q2 FY27", date(2026, 9, 30), 0.268),
            ]:
                FinancialStatement.objects.update_or_create(
                    company=comp,
                    period_type="QUARTERLY",
                    fiscal_label=q_label,
                    defaults={
                        "period_end_date": q_dt,
                        "currency": spec["currency"],
                        "unit": "Raw Currency",
                        "revenue": Decimal(f"{b['rev'] * q_mult:.2f}"),
                        "gross_profit": Decimal(f"{b['gp'] * q_mult:.2f}"),
                        "operating_income": Decimal(f"{b['ebit'] * q_mult:.2f}"),
                        "ebitda": Decimal(f"{b['ebitda'] * q_mult:.2f}"),
                        "net_income": Decimal(f"{b['ni'] * q_mult:.2f}"),
                        "eps": Decimal(f"{b['eps'] * q_mult:.4f}"),
                        "operating_cash_flow": Decimal(f"{b['ocf'] * q_mult:.2f}"),
                        "capital_expenditure": Decimal(f"{b['capex'] * q_mult:.2f}"),
                        "free_cash_flow": Decimal(f"{b['fcf'] * q_mult:.2f}"),
                        "source": "Demo Quarterly Filings",
                        "is_demo_data": True,
                    },
                )

            for l_idx, (ex, sym, px) in enumerate(spec["listings"]):
                inst, _ = Instrument.objects.update_or_create(
                    exchange=ex,
                    symbol=sym,
                    defaults={
                        "company": comp,
                        "display_name": f"{comp.name} ({ex.code})",
                        "instrument_type": "EQUITY",
                        "isin": spec["isin"],
                        "currency": spec["currency"],
                        "shares_outstanding": spec["shares"],
                        "float_shares": int(spec["shares"] * 0.65),
                        "data_source": "Demo Equities Feed",
                        "is_demo_data": True,
                    },
                )
                has_ob = l_idx == 0 and idx_c % 3 != 2  # Vary availability to demonstrate explicit N/A handling
                seed_bars_and_quote(
                    inst,
                    px,
                    vol_base=rng.randint(2_200_000, 18_000_000),
                    has_ob=has_ob,
                    drift=0.0005 if idx_c % 2 == 0 else 0.0002,
                    sigma=0.014 if spec["slug"] != "nvidia-corp" else 0.022,
                )
                created_instruments[f"{ex.code}:{sym}"] = inst

        # 4. Gold Observations (90 trading days for Mumbai & Delhi)
        gold_base_usd = 2595.0
        fx_base = 84.10
        gold_rows = []
        for city_idx, city in enumerate(["Mumbai", "Delhi"]):
            city_premium = 0.55 if city == "Mumbai" else 0.70
            g_px = gold_base_usd
            fx_px = fx_base
            for d_off in range(89, -1, -1):
                obs_dt = end_date - timedelta(days=d_off)
                g_px = max(2200.0, g_px * (1.0 + rng.gauss(0.0006, 0.0065)))
                fx_px = max(80.0, fx_px + rng.gauss(0.005, 0.04))
                raw_g = (g_px * fx_px) / 31.1034768
                dom_24k_10g = raw_g * 1.06 * (1.0 + city_premium / 100.0) * 1.03 * 10.0
                dom_22k_10g = dom_24k_10g * (22.0 / 24.0)
                gold_rows.append(
                    GoldObservation(
                        date=obs_dt,
                        city=city,
                        intl_spot_usd_per_oz=Decimal(f"{g_px:.2f}"),
                        gold_futures_usd_per_oz=Decimal(f"{g_px + 8.5:.2f}"),
                        usd_inr_rate=Decimal(f"{fx_px:.4f}"),
                        domestic_24k_per_10g_inr=Decimal(f"{dom_24k_10g:.2f}"),
                        domestic_22k_per_10g_inr=Decimal(f"{dom_22k_10g:.2f}"),
                        domestic_premium_pct=Decimal(f"{city_premium:.2f}"),
                        import_duty_pct=Decimal("6.00"),
                        gst_pct=Decimal("3.00"),
                        dxy_index=Decimal(f"{105.4 + rng.gauss(0, 0.4):.2f}"),
                        us_10y_yield_pct=Decimal(f"{4.28 + rng.gauss(0, 0.04):.2f}"),
                        source="Demo Bullion & FX Reference Feed",
                        is_demo_data=True,
                        observed_at=now,
                    )
                )
        GoldObservation.objects.all().delete()
        GoldObservation.objects.bulk_create(gold_rows)

        # 5. Corporate Actions
        action_specs = [
            ("NSE:TCS", "DIVIDEND", date(2027, 1, 16), "Interim Dividend Declaration", "₹22 per share interim dividend (demo record).", 22.0, "INR"),
            ("NSE:RELIANCE", "EARNINGS", date(2027, 1, 20), "Q3 FY27 Financial Results", "Quarterly consolidated earnings announcement.", None, "INR"),
            ("NASDAQ:AAPL", "EARNINGS", date(2027, 1, 28), "Q1 FY27 Earnings Call", "Quarterly revenue & Services margin update.", None, "USD"),
            ("NASDAQ:NVDA", "EARNINGS", date(2027, 2, 18), "Q4 FY27 Data Center Results", "Quarterly Blackwell GPU revenue commentary.", None, "USD"),
            ("NSE:HDFCBANK", "EARNINGS", date(2027, 1, 18), "Q3 FY27 Net Interest Margin Update", "Quarterly deposit growth & asset quality filing.", None, "INR"),
        ]
        for key, atype, dt, title, details, val, ccy in action_specs:
            inst = created_instruments.get(key)
            if inst:
                CorporateAction.objects.get_or_create(
                    instrument=inst,
                    action_type=atype,
                    ex_date=dt,
                    title=title,
                    defaults={
                        "details": details,
                        "value": Decimal(str(val)) if val is not None else None,
                        "currency": ccy,
                        "source": "Demo Exchange Calendar",
                        "is_demo_data": True,
                    },
                )

        # 6. News Articles + Sentiment + Instrument Links
        news_specs = [
            (
                "TCS wins multi-year European cloud modernization deal; margins remain steady",
                "Demo Financial Wire",
                "https://example.com/news/tcs-cloud-deal",
                "India", "IN", "Corporate Deals", "Information Technology",
                "Tata Consultancy Services disclosed a multi-year cloud migration contract in Europe, supporting order-book visibility for FY27.",
                ["Confirmed enterprise cloud contract win", "Operating margin discipline maintained near 24-25%"],
                "Could support near-term IT services sentiment if client discretionary spend stabilizes.",
                ["NSE:TCS", "BSE:532540"],
            ),
            (
                "Reliance expands retail footprint and digital subscriber ARPU in quarterly update",
                "Demo Exchange Disclosures",
                "https://example.com/news/reliance-retail-jio",
                "India", "IN", "Earnings & Operations", "Energy & Conglomerates",
                "Reliance Industries reported steady subscriber additions in telecom alongside disciplined refining throughput.",
                ["Telecom ARPU trended higher", "Refining margins balanced by retail expansion"],
                "Diversified cash flows mitigate cyclical refining spread volatility.",
                ["NSE:RELIANCE", "BSE:500325"],
            ),
            (
                "Indian 24K gold prices hold firm as USD/INR hovers near 84.65 ahead of festive buying",
                "Demo Bullion Desk",
                "https://example.com/news/india-gold-usdinr",
                "India", "GOLD", "Commodities & FX", "Precious Metals",
                "Domestic gold prices in Mumbai and Delhi stayed supported due to mild rupee depreciation and steady wedding-season physical demand.",
                ["USD/INR near 84.65 cushions landed INR price", "Domestic premiums remain positive"],
                "Any sharp US Treasury yield spike could weigh on USD spot gold even if FX offers partial support.",
                [],
            ),
            (
                "NVIDIA data-center demand outlook remains strong while analysts debate valuation multiples",
                "Demo US Market Brief",
                "https://example.com/news/nvda-datacenter",
                "United States", "US", "Semiconductors & AI", "Information Technology",
                "Brokerage analysts expect hyperscaler AI capital expenditure to remain elevated, though high forward valuation multiples increase sensitivity to guidance.",
                ["Hyperscaler CapEx remains a key revenue driver", "Analyst debate centers on gross margin normalization"],
                "High valuation implies elevated sensitivity to any sequential deceleration.",
                ["NASDAQ:NVDA"],
            ),
            (
                "Federal Reserve minutes signal data-dependent rate path amid sticky services inflation",
                "Demo Macro Wire",
                "https://example.com/news/fed-minutes-macro",
                "United States", "GLOBAL", "Monetary Policy", "Macroeconomics",
                "Policymakers emphasized patience before cutting policy rates further, keeping US 10-year yields and the US dollar supported.",
                ["Higher-for-longer rate risk remains", "Yields and DXY influence global equity and gold valuations"],
                "Elevated real yields can create headwinds for non-yielding gold and long-duration growth equities.",
                ["NASDAQ:MSFT", "NASDAQ:AAPL"],
            ),
            (
                "HDFC Bank focuses on deposit mobilization to normalize loan-to-deposit ratio",
                "Demo Banking Monitor",
                "https://example.com/news/hdfc-deposit-growth",
                "India", "IN", "Banking & Credit", "Financial Services",
                "HDFC Bank emphasized steady retail branch deposit growth while moderating wholesale loan expansion.",
                ["Retail deposit growth outpaced credit growth", "Asset quality metrics remained stable"],
                "Improving funding mix may gradually stabilize net interest margins over coming quarters.",
                ["NSE:HDFCBANK", "NSE:ICICIBANK"],
            ),
        ]

        for idx_n, (headline, pub, url, country, scope, topic, sec, summary, claims, impl, links) in enumerate(news_specs):
            chash = canonical_article_hash(headline, pub)
            sent_res = classify_article_sentiment(headline, summary)
            article, _ = NewsArticle.objects.update_or_create(
                canonical_hash=chash,
                defaults={
                    "headline": headline,
                    "publisher": pub,
                    "source_url": url,
                    "country": country,
                    "market_scope": scope,
                    "topic": topic,
                    "sector": sec,
                    "original_summary": summary,
                    "key_claims": claims,
                    "market_implications": impl,
                    "epistemic_type": sent_res["epistemic_type"],
                    "is_demo_data": True,
                    "published_at": now - timedelta(hours=idx_n * 5),
                },
            )
            SentimentAnalysis.objects.update_or_create(
                article=article,
                defaults={
                    "label": sent_res["label"],
                    "confidence": Decimal(str(sent_res["confidence"])),
                    "earnings_effect": "Indirect / monitor upcoming filing",
                    "valuation_effect": "Sentiment-driven multiple sensitivity",
                    "macro_or_gold_effect": "FX / yield channel" if scope in {"GOLD", "GLOBAL"} else "Sector specific",
                    "rationale": sent_res["rationale"],
                },
            )
            for lkey in links:
                inst = created_instruments.get(lkey)
                if inst:
                    ArticleInstrumentLink.objects.get_or_create(
                        article=article,
                        instrument=inst,
                        defaults={
                            "relevance_score": Decimal("0.90"),
                            "impact_hypothesis": impl,
                        },
                    )

        # 7. Seed initial statistical forecasts so Dashboard "Recent Forecasts" is populated
        if not ForecastRecord.objects.exists():
            for key in ["NSE:RELIANCE", "NSE:TCS", "NASDAQ:AAPL"]:
                inst = created_instruments.get(key)
                if not inst:
                    continue
                bars = list(
                    HistoricalPrice.objects.filter(instrument=inst, timeframe="1D")
                    .order_by("date")
                    .values("date", "open", "high", "low", "close", "volume")
                )
                fc = generate_stock_forecast(bars, horizon_days=5, near_flat_threshold_pct=0.75)
                if fc.get("sufficient_evidence"):
                    rec = ForecastRecord.objects.create(
                        instrument=inst,
                        horizon_days=5,
                        near_flat_threshold_pct=Decimal("0.75"),
                        base_price=Decimal(str(fc["base_price"])),
                        estimated_return_pct=Decimal(str(fc["estimated_return_pct"])),
                        price_range_low=Decimal(str(fc["estimated_price_range"]["low"])),
                        price_range_high=Decimal(str(fc["estimated_price_range"]["high"])),
                        prob_positive=Decimal(str(fc["probabilities"]["positive_pct"])),
                        prob_negative=Decimal(str(fc["probabilities"]["negative_pct"])),
                        prob_near_flat=Decimal(str(fc["probabilities"]["near_flat_pct"])),
                        expected_upside_pct=Decimal(str(fc["expected_upside_pct"])),
                        expected_downside_pct=Decimal(str(fc["expected_downside_pct"])),
                        confidence_label=fc["confidence"],
                        model_name=fc["model_name"],
                        sufficient_evidence=True,
                        key_factors=fc["key_factors"],
                        major_risks=["Demo statistical estimate; historical calibration only."],
                        metadata={},
                        is_demo_data=True,
                        as_of=now,
                    )
                    wf = fc["walk_forward_performance"]
                    ForecastEvaluation.objects.create(
                        forecast=rec,
                        folds_evaluated=wf["folds_evaluated"],
                        directional_accuracy_pct=Decimal(str(wf["directional_accuracy_pct"])),
                        mae_return_pct=Decimal(str(wf["mae_return_pct"])),
                        rmse_return_pct=Decimal(str(wf["rmse_return_pct"])),
                        net_strategy_return_after_costs_pct=Decimal(str(wf["net_backtest_return_pct"])),
                        transaction_cost_bps=Decimal("10.00"),
                        notes=wf["leakage_guard"],
                    )

        # 8. Demo User, Portfolio, Watchlist, AlertRule
        demo_user, created = User.objects.get_or_create(
            username="demo",
            defaults={"email": "demo@arthapulse.local"},
        )
        if created:
            demo_user.set_password("DemoPass123!")
            demo_user.save()
        UserProfile.objects.get_or_create(user=demo_user)

        port, p_created = Portfolio.objects.get_or_create(
            user=demo_user,
            name="Core India & US Demo Portfolio",
            defaults={
                "description": "Sample multi-market portfolio tracking NSE & Nasdaq equities.",
                "base_currency": "INR",
                "cost_basis_method": "WEIGHTED_AVG",
                "benchmark_symbol": "NIFTY50",
            },
        )
        if p_created:
            PortfolioTransaction.objects.create(
                portfolio=port,
                tx_type="DEPOSIT",
                tx_date=date(2026, 6, 1),
                amount=Decimal("500000.00"),
                currency="INR",
                notes="Initial demo capital deposit",
            )
            for key, qty, px, ccy in [
                ("NSE:RELIANCE", 35, 2810.0, "INR"),
                ("NSE:TCS", 25, 3980.0, "INR"),
                ("NSE:HDFCBANK", 60, 1690.0, "INR"),
                ("NASDAQ:AAPL", 5, 214.0, "USD"),
            ]:
                inst = created_instruments.get(key)
                if inst:
                    PortfolioTransaction.objects.create(
                        portfolio=port,
                        instrument=inst,
                        tx_type="BUY",
                        tx_date=date(2026, 7, 15),
                        quantity=Decimal(str(qty)),
                        price=Decimal(str(px)),
                        fees=Decimal("25.00"),
                        taxes=Decimal("40.00"),
                        currency=ccy,
                        notes="Demo initial allocation",
                    )

        wl, wl_created = Watchlist.objects.get_or_create(
            user=demo_user,
            name="Core Research Watchlist",
            defaults={"strategy_or_sector": "Large-Cap India & US Tech"},
        )
        if wl_created:
            for key, target in [("NSE:INFY", 2050.0), ("NASDAQ:NVDA", 155.0), ("NSE:SUNPHARMA", 1980.0)]:
                inst = created_instruments.get(key)
                if inst:
                    WatchlistItem.objects.create(
                        watchlist=wl,
                        instrument=inst,
                        target_price=Decimal(str(target)),
                        notes="Demo watchlist target",
                    )

        if not AlertRule.objects.filter(user=demo_user).exists() and "NSE:RELIANCE" in created_instruments:
            AlertRule.objects.create(
                user=demo_user,
                instrument=created_instruments["NSE:RELIANCE"],
                rule_type="PRICE_ABOVE",
                threshold_value=Decimal("2900.00"),
                is_active=True,
                notify_email=False,
            )

        # 9. Provider Configuration Status Rows
        providers_meta = [
            ("Demo Market Provider", "EQUITIES_FX_GOLD", True, True, True, True, True, True, "ACTIVE_DEMO", "Builtin deterministic sample dataset."),
            ("Twelve Data", "EQUITIES_FX", True, True, False, True, False, bool(settings.TWELVE_DATA_API_KEY), "CONFIGURED" if settings.TWELVE_DATA_API_KEY else "NOT_CONFIGURED", "Set TWELVE_DATA_API_KEY in .env to enable."),
            ("Alpha Vantage", "EQUITIES_FX_NEWS", True, True, False, True, True, bool(settings.ALPHA_VANTAGE_API_KEY), "CONFIGURED" if settings.ALPHA_VANTAGE_API_KEY else "NOT_CONFIGURED", "Set ALPHA_VANTAGE_API_KEY in .env to enable."),
            ("Finnhub", "US_EQUITIES_NEWS", False, True, False, False, True, bool(settings.FINNHUB_API_KEY), "CONFIGURED" if settings.FINNHUB_API_KEY else "NOT_CONFIGURED", "Set FINNHUB_API_KEY in .env to enable."),
            ("OpenAI-Compatible LLM", "AI_EXPLAINER", False, False, False, False, True, bool(settings.LLM_API_KEY), "CONFIGURED" if settings.LLM_API_KEY else "RULE_BASED_FALLBACK", "Set LLM_API_KEY in .env for LLM narrative synthesis."),
        ]
        for pname, ptype, s_in, s_us, s_g, s_fx, s_n, is_cfg, st, note in providers_meta:
            ProviderConfig.objects.update_or_create(
                name=pname,
                defaults={
                    "provider_type": ptype,
                    "supports_india": s_in,
                    "supports_us": s_us,
                    "supports_gold": s_g,
                    "supports_fx": s_fx,
                    "supports_news": s_n,
                    "is_configured": is_cfg,
                    "status": st,
                    "last_checked_at": now,
                    "notes": note,
                },
            )

        self.stdout.write(self.style.SUCCESS("Successfully seeded ArthaPulse demo dataset."))
