from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.market_data.models import HistoricalPrice, Instrument
from .indicators import compute_technical_indicators
from .order_flow import build_order_flow_snapshot


class OrderFlowDetailView(APIView):
    def get(self, request, instrument_id: int):
        instrument = get_object_or_404(
            Instrument.objects.select_related("exchange", "quote"), pk=instrument_id
        )
        return Response(build_order_flow_snapshot(instrument))


class TechnicalIndicatorsView(APIView):
    def get(self, request, instrument_id: int):
        instrument = get_object_or_404(
            Instrument.objects.select_related("exchange", "exchange__market"), pk=instrument_id
        )
        bars = list(
            HistoricalPrice.objects.filter(instrument=instrument, timeframe="1D")
            .order_by("date")
            .values("date", "open", "high", "low", "close", "volume")
        )
        bench_symbol = "NIFTY50" if instrument.exchange.market.code == "IN" else "SP500"
        bench_bars = list(
            HistoricalPrice.objects.filter(
                instrument__symbol=bench_symbol, timeframe="1D"
            )
            .order_by("date")
            .values("date", "open", "high", "low", "close", "volume")
        )
        data = compute_technical_indicators(bars, bench_bars)
        data["symbol"] = instrument.symbol
        data["exchange"] = instrument.exchange.code
        data["benchmark_symbol"] = bench_symbol
        return Response(data)
