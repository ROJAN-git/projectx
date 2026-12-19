from rest_framework import serializers
from apps.market_data.serializers import InstrumentListSerializer
from .models import Watchlist, WatchlistItem


class WatchlistItemSerializer(serializers.ModelSerializer):
    instrument_detail = InstrumentListSerializer(source="instrument", read_only=True)

    class Meta:
        model = WatchlistItem
        fields = ["id", "watchlist", "instrument", "instrument_detail", "target_price", "notes", "added_at"]


class WatchlistSerializer(serializers.ModelSerializer):
    items = WatchlistItemSerializer(many=True, read_only=True)

    class Meta:
        model = Watchlist
        fields = ["id", "name", "strategy_or_sector", "created_at", "items"]
