from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.fundamentals.ratios import compute_instrument_ratios
from apps.market_data.models import CorporateAction, HistoricalPrice, Instrument
from apps.news.models import ArticleInstrumentLink
from .engine import ALLOWED_HORIZONS, generate_stock_forecast
from .models import ForecastEvaluation, ForecastRecord
from .serializers import ForecastRecordSerializer


class StockForecastCreateView(APIView):
    def post(self, request):
        instrument_id = request.data.get("instrument_id")
        horizon_days = int(request.data.get("horizon_days", 5))
        near_flat = float(request.data.get("near_flat_threshold_pct", 0.75))
        benchmark_id = request.data.get("benchmark_id")

        if not instrument_id:
            return Response(
                {"detail": "instrument_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if horizon_days not in ALLOWED_HORIZONS:
            return Response(
                {"detail": f"horizon_days must be one of {sorted(ALLOWED_HORIZONS)}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        instrument = get_object_or_404(
            Instrument.objects.select_related("exchange", "exchange__market", "company"),
            pk=instrument_id,
        )
        bars = list(
            HistoricalPrice.objects.filter(instrument=instrument, timeframe="1D")
            .order_by("date")
            .values("date", "open", "high", "low", "close", "volume")
        )

        if benchmark_id:
            bench_bars = list(
                HistoricalPrice.objects.filter(instrument_id=benchmark_id, timeframe="1D")
                .order_by("date")
                .values("date", "open", "high", "low", "close", "volume")
            )
        else:
            bench_symbol = "NIFTY50" if instrument.exchange.market.code == "IN" else "SP500"
            bench_bars = list(
                HistoricalPrice.objects.filter(instrument__symbol=bench_symbol, timeframe="1D")
                .order_by("date")
                .values("date", "open", "high", "low", "close", "volume")
            )

        result = generate_stock_forecast(
            bars=bars,
            horizon_days=horizon_days,
            near_flat_threshold_pct=near_flat,
            benchmark_bars=bench_bars,
        )

        if not result.get("sufficient_evidence"):
            return Response(result, status=status.HTTP_200_OK)

        # Fundamental, news sentiment, and event risk context
        ratios_data = compute_instrument_ratios(instrument)
        rmap = {r["key"]: r["display_value"] for r in ratios_data.get("ratios", [])}
        news_links = ArticleInstrumentLink.objects.select_related(
            "article", "article__sentiment"
        ).filter(instrument=instrument)[:5]
        sentiment_summary = [
            {
                "headline": lk.article.headline,
                "sentiment": lk.article.sentiment.label if hasattr(lk.article, "sentiment") else "NEUTRAL",
                "published_at": lk.article.published_at.isoformat(),
                "source": lk.article.publisher,
            }
            for lk in news_links
        ]
        upcoming_events = list(
            CorporateAction.objects.filter(instrument=instrument).values(
                "action_type", "ex_date", "title"
            )[:5]
        )

        major_risks = [
            "Model assumes historical return-volatility relationships persist; sudden macro/earnings shocks can invalidate intervals.",
            f"20D annualized volatility is {result['technicals']['volatility']['annualized_vol_20d_pct']}%.",
        ]
        if upcoming_events:
            major_risks.append(
                f"Tracked corporate/earnings events near horizon: {upcoming_events[0]['title']} ({upcoming_events[0]['ex_date']})."
            )

        record = ForecastRecord.objects.create(
            instrument=instrument,
            horizon_days=horizon_days,
            near_flat_threshold_pct=near_flat,
            base_price=result["base_price"],
            estimated_return_pct=result["estimated_return_pct"],
            price_range_low=result["estimated_price_range"]["low"],
            price_range_high=result["estimated_price_range"]["high"],
            prob_positive=result["probabilities"]["positive_pct"],
            prob_negative=result["probabilities"]["negative_pct"],
            prob_near_flat=result["probabilities"]["near_flat_pct"],
            expected_upside_pct=result["expected_upside_pct"],
            expected_downside_pct=result["expected_downside_pct"],
            confidence_label=result["confidence"],
            model_name=result["model_name"],
            sufficient_evidence=True,
            key_factors=result["key_factors"],
            major_risks=major_risks,
            metadata={
                "fundamental_context": {
                    "pe_ratio": rmap.get("pe_ratio", "N/A"),
                    "roe": rmap.get("roe", "N/A"),
                    "debt_to_equity": rmap.get("debt_to_equity", "N/A"),
                },
                "news_sentiment": sentiment_summary,
                "upcoming_events": [
                    {**e, "ex_date": str(e["ex_date"])} for e in upcoming_events
                ],
            },
            is_demo_data=instrument.is_demo_data,
            as_of=timezone.now(),
        )
        wf = result["walk_forward_performance"]
        ForecastEvaluation.objects.create(
            forecast=record,
            folds_evaluated=wf["folds_evaluated"],
            directional_accuracy_pct=wf["directional_accuracy_pct"],
            mae_return_pct=wf["mae_return_pct"],
            rmse_return_pct=wf["rmse_return_pct"],
            net_strategy_return_after_costs_pct=wf["net_backtest_return_pct"],
            transaction_cost_bps=wf["transaction_cost_bps"],
            notes=wf["leakage_guard"],
        )

        result["forecast_id"] = record.id
        result["instrument"] = {
            "id": instrument.id,
            "symbol": instrument.symbol,
            "display_name": instrument.display_name,
            "exchange": instrument.exchange.code,
            "currency": instrument.currency,
            "is_demo_data": instrument.is_demo_data,
        }
        result["fundamental_context"] = record.metadata["fundamental_context"]
        result["news_sentiment"] = sentiment_summary
        result["upcoming_events"] = record.metadata["upcoming_events"]
        result["major_risks"] = major_risks
        return Response(result, status=status.HTTP_200_OK)


class StockForecastHistoryView(APIView):
    def get(self, request, instrument_id: int):
        forecasts = ForecastRecord.objects.select_related(
            "instrument", "instrument__exchange", "evaluation"
        ).filter(instrument_id=instrument_id)[:10]
        return Response({"results": ForecastRecordSerializer(forecasts, many=True).data})
