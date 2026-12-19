from django.db.models import Q
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.market_data.models import CorporateAction, Instrument
from apps.market_data.serializers import CorporateActionSerializer, InstrumentListSerializer


class IndianIndicesView(APIView):
    def get(self, request):
        indices = (
            Instrument.objects.select_related("exchange", "exchange__market", "company", "quote")
            .filter(exchange__market__code="IN", instrument_type="INDEX", is_active=True)
            .order_by("symbol")
        )
        return Response(
            {
                "market": "India",
                "currency": "INR",
                "results": InstrumentListSerializer(indices, many=True).data,
            }
        )


class IndianStocksView(APIView):
    def get(self, request):
        qs = Instrument.objects.select_related(
            "exchange", "exchange__market", "company", "quote"
        ).filter(
            exchange__market__code="IN",
            instrument_type="EQUITY",
            is_active=True,
        )

        exchange = request.query_params.get("exchange")
        if exchange and exchange.upper() in {"NSE", "BSE"}:
            qs = qs.filter(exchange__code=exchange.upper())

        sector = request.query_params.get("sector")
        if sector:
            qs = qs.filter(company__sector__iexact=sector)

        industry = request.query_params.get("industry")
        if industry:
            qs = qs.filter(company__industry__icontains=industry)

        search = request.query_params.get("search")
        if search:
            qs = qs.filter(
                Q(symbol__icontains=search)
                | Q(display_name__icontains=search)
                | Q(isin__icontains=search)
                | Q(company__name__icontains=search)
            )

        min_price = request.query_params.get("min_price")
        if min_price:
            qs = qs.filter(quote__price__gte=float(min_price))

        max_price = request.query_params.get("max_price")
        if max_price:
            qs = qs.filter(quote__price__lte=float(max_price))

        min_volume = request.query_params.get("min_volume")
        if min_volume:
            qs = qs.filter(quote__volume__gte=int(min_volume))

        cap = request.query_params.get("cap")
        if cap == "large":
            qs = qs.filter(quote__market_cap__gte=200_000_000_000)  # >= 20,000 Cr INR
        elif cap == "mid":
            qs = qs.filter(
                quote__market_cap__gte=50_000_000_000,
                quote__market_cap__lt=200_000_000_000,
            )
        elif cap == "small":
            qs = qs.filter(quote__market_cap__lt=50_000_000_000)

        sort = request.query_params.get("sort", "symbol")
        sort_map = {
            "symbol": "symbol",
            "-change_pct": "-quote__change_pct",
            "change_pct": "quote__change_pct",
            "-volume": "-quote__volume",
            "-market_cap": "-quote__market_cap",
            "price": "quote__price",
            "-price": "-quote__price",
        }
        qs = qs.order_by(sort_map.get(sort, "symbol"))

        sectors = sorted(
            set(
                Instrument.objects.filter(
                    exchange__market__code="IN", instrument_type="EQUITY"
                )
                .exclude(company__isnull=True)
                .values_list("company__sector", flat=True)
            )
        )

        return Response(
            {
                "market": "India (NSE & BSE)",
                "currency": "INR",
                "count": qs.count(),
                "sectors": sectors,
                "note": "NSE and BSE instruments remain distinct exchange securities.",
                "results": InstrumentListSerializer(qs, many=True).data,
            }
        )


class IndianMoversView(APIView):
    def get(self, request):
        base = (
            Instrument.objects.select_related("exchange", "exchange__market", "company", "quote")
            .filter(
                exchange__market__code="IN",
                instrument_type="EQUITY",
                quote__isnull=False,
            )
        )
        gainers = base.order_by("-quote__change_pct")[:5]
        losers = base.order_by("quote__change_pct")[:5]
        active = base.order_by("-quote__volume")[:5]
        return Response(
            {
                "gainers": InstrumentListSerializer(gainers, many=True).data,
                "losers": InstrumentListSerializer(losers, many=True).data,
                "most_active": InstrumentListSerializer(active, many=True).data,
            }
        )


class IndianCorporateActionsView(APIView):
    def get(self, request):
        actions = CorporateAction.objects.select_related(
            "instrument", "instrument__exchange"
        ).filter(instrument__exchange__market__code="IN")[:30]
        return Response({"results": CorporateActionSerializer(actions, many=True).data})
