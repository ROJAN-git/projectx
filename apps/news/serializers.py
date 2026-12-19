from rest_framework import serializers
from .models import ArticleInstrumentLink, NewsArticle, SentimentAnalysis


class SentimentSerializer(serializers.ModelSerializer):
    class Meta:
        model = SentimentAnalysis
        fields = [
            "label",
            "confidence",
            "earnings_effect",
            "valuation_effect",
            "macro_or_gold_effect",
            "rationale",
        ]


class ArticleInstrumentLinkSerializer(serializers.ModelSerializer):
    symbol = serializers.CharField(source="instrument.symbol", read_only=True)
    exchange = serializers.CharField(source="instrument.exchange.code", read_only=True)
    display_name = serializers.CharField(source="instrument.display_name", read_only=True)

    class Meta:
        model = ArticleInstrumentLink
        fields = [
            "instrument",
            "symbol",
            "exchange",
            "display_name",
            "relevance_score",
            "impact_hypothesis",
        ]


class NewsArticleSerializer(serializers.ModelSerializer):
    sentiment = SentimentSerializer(read_only=True)
    instrument_links = ArticleInstrumentLinkSerializer(many=True, read_only=True)

    class Meta:
        model = NewsArticle
        fields = [
            "id",
            "headline",
            "publisher",
            "source_url",
            "country",
            "market_scope",
            "topic",
            "sector",
            "original_summary",
            "key_claims",
            "market_implications",
            "epistemic_type",
            "analysis_version",
            "is_demo_data",
            "published_at",
            "retrieved_at",
            "sentiment",
            "instrument_links",
        ]
