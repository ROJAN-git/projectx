from datetime import datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import GoldForecast, GoldObservation
from .serializers import GoldObservationSerializer
from .service import convert_international_gold_to_inr, generate_weekly_gold_forecast


class GoldOverviewView(APIView):
    def get(self, request):
        city = request.query_params.get("city", "Mumbai")
        obs = list(GoldObservation.objects.filter(city__iexact=city).order_by("-date")[:90])
        if not obs:
            obs = list(GoldObservation.objects.all().order_by("-date")[:90])
        if not obs:
            return Response({"available": False, "detail": "No gold observations available."})

        latest = obs[0]
        prev = obs[1] if len(obs) > 1 else obs[0]
        change_24k_10g = float(latest.domestic_24k_per_10g_inr) - float(prev.domestic_24k_per_10g_inr)
        change_24k_pct = (
            (change_24k_10g / float(prev.domestic_24k_per_10g_inr)) * 100.0
            if float(prev.domestic_24k_per_10g_inr) > 0
            else 0.0
        )

        conversion = convert_international_gold_to_inr(
            intl_usd_per_oz=float(latest.intl_spot_usd_per_oz),
            usd_inr_rate=float(latest.usd_inr_rate),
            import_duty_pct=float(latest.import_duty_pct),
            domestic_premium_pct=float(latest.domestic_premium_pct),
            gst_pct=float(latest.gst_pct),
            observed_retail_24k_per_10g=float(latest.domestic_24k_per_10g_inr),
        )
        ordered_obs = list(reversed(obs))

        return Response(
            {
                "available": True,
                "city": latest.city,
                "is_demo_data": latest.is_demo_data,
                "source": latest.source,
                "observed_at": latest.observed_at.isoformat(),
                "latest": {
                    "intl_spot_usd_per_oz": float(latest.intl_spot_usd_per_oz),
                    "gold_futures_usd_per_oz": float(latest.gold_futures_usd_per_oz)
                    if latest.gold_futures_usd_per_oz
                    else None,
                    "usd_inr_rate": float(latest.usd_inr_rate),
                    "domestic_24k_per_10g_inr": float(latest.domestic_24k_per_10g_inr),
                    "domestic_24k_per_gram_inr": round(float(latest.domestic_24k_per_10g_inr) / 10.0, 2),
                    "domestic_22k_per_10g_inr": float(latest.domestic_22k_per_10g_inr),
                    "domestic_22k_per_gram_inr": round(float(latest.domestic_22k_per_10g_inr) / 10.0, 2),
                    "change_24k_10g_inr": round(change_24k_10g, 2),
                    "change_24k_pct": round(change_24k_pct, 2),
                    "dxy_index": float(latest.dxy_index) if latest.dxy_index else None,
                    "us_10y_yield_pct": float(latest.us_10y_yield_pct) if latest.us_10y_yield_pct else None,
                },
                "indicative_conversion": conversion,
                "history": GoldObservationSerializer(ordered_obs, many=True).data,
            }
        )


class GoldConvertView(APIView):
    def post(self, request):
        try:
            intl_usd = float(request.data["intl_usd_per_oz"])
            usd_inr = float(request.data["usd_inr_rate"])
            duty = float(request.data.get("import_duty_pct", 6.0))
            premium = float(request.data.get("domestic_premium_pct", 0.5))
            gst = float(request.data.get("gst_pct", 3.0))
            making = float(request.data.get("making_charge_pct", 0.0))
            obs_retail = request.data.get("observed_retail_24k_per_10g")
            obs_val = float(obs_retail) if obs_retail not in (None, "") else None
            return Response(
                convert_international_gold_to_inr(
                    intl_usd_per_oz=intl_usd,
                    usd_inr_rate=usd_inr,
                    import_duty_pct=duty,
                    domestic_premium_pct=premium,
                    gst_pct=gst,
                    making_charge_pct=making,
                    observed_retail_24k_per_10g=obs_val,
                )
            )
        except (KeyError, ValueError, TypeError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class GoldForecastView(APIView):
    def post(self, request):
        purity = request.data.get("purity", "24K").upper()
        if purity not in {"24K", "22K"}:
            return Response({"detail": "purity must be 24K or 22K."}, status=status.HTTP_400_BAD_REQUEST)
        city = request.data.get("city", "Mumbai")
        fx_shock = float(request.data.get("fx_shock_pct", 0.0))
        neutral_band = float(request.data.get("neutral_band_pct", 0.6))

        rows = list(
            GoldObservation.objects.filter(city__iexact=city)
            .order_by("date")
            .values(
                "date",
                "intl_spot_usd_per_oz",
                "usd_inr_rate",
                "domestic_24k_per_10g_inr",
                "domestic_22k_per_10g_inr",
                "dxy_index",
                "us_10y_yield_pct",
            )
        )
        if not rows:
            rows = list(
                GoldObservation.objects.all()
                .order_by("date")
                .values(
                    "date",
                    "intl_spot_usd_per_oz",
                    "usd_inr_rate",
                    "domestic_24k_per_10g_inr",
                    "domestic_22k_per_10g_inr",
                    "dxy_index",
                    "us_10y_yield_pct",
                )
            )
        result = generate_weekly_gold_forecast(
            rows, purity=purity, city=city, fx_shock_pct=fx_shock, neutral_band_pct=neutral_band
        )
        if result.get("sufficient_evidence"):
            GoldForecast.objects.create(
                city=city,
                purity=purity,
                forecast_start_date=datetime.strptime(result["forecast_start_date"], "%Y-%m-%d").date(),
                forecast_end_date=datetime.strptime(result["forecast_end_date"], "%Y-%m-%d").date(),
                last_domestic_per_10g_inr=result["last_domestic_per_10g_inr"],
                intl_spot_usd_per_oz=result["intl_spot_usd_per_oz"],
                usd_inr_rate=result["usd_inr_rate"],
                estimated_change_pct=result["estimated_change_pct"],
                estimated_range_low_10g_inr=result["estimated_range_per_10g_inr"]["low"],
                estimated_range_high_10g_inr=result["estimated_range_per_10g_inr"]["high"],
                prob_bullish=result["probabilities"]["bullish_pct"],
                prob_neutral=result["probabilities"]["neutral_pct"],
                prob_bearish=result["probabilities"]["bearish_pct"],
                drivers_up=result["drivers_up"],
                drivers_down=result["drivers_down"],
                missing_inputs=result["missing_inputs"],
                is_demo_data=True,
            )
        return Response(result)
