from rest_framework import serializers
from .models import GoldForecast, GoldObservation


class GoldObservationSerializer(serializers.ModelSerializer):
    class Meta:
        model = GoldObservation
        fields = [
            "date",
            "city",
            "intl_spot_usd_per_oz",
            "gold_futures_usd_per_oz",
            "usd_inr_rate",
            "domestic_24k_per_10g_inr",
            "domestic_22k_per_10g_inr",
            "domestic_premium_pct",
            "import_duty_pct",
            "gst_pct",
            "dxy_index",
            "us_10y_yield_pct",
            "source",
            "is_demo_data",
            "observed_at",
        ]


class GoldForecastSerializer(serializers.ModelSerializer):
    class Meta:
        model = GoldForecast
        fields = "__all__"
