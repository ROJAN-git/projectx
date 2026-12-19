from django.db import models
from apps.market_data.models import Instrument


class NewsArticle(models.Model):
    """Stores curated/ingested news metadata, original summaries, and provenance."""

    EPISTEMIC_CHOICES = [
        ("CONFIRMED_FACT", "Confirmed Fact / Filing"),
        ("ANALYST_OPINION", "Analyst Opinion"),
        ("SPECULATION", "Market Speculation / Unconfirmed"),
    ]

    headline = models.CharField(max_length=320)
    canonical_hash = models.CharField(max_length=64, unique=True)
    publisher = models.CharField(max_length=120)
    source_url = models.URLField(max_length=500)
    country = models.CharField(max_length=40, default="Global")
    market_scope = models.CharField(max_length=16, default="GLOBAL")  # IN, US, GOLD, GLOBAL
    topic = models.CharField(max_length=80, default="Markets")
    sector = models.CharField(max_length=100, blank=True)
    original_summary = models.TextField()
    key_claims = models.JSONField(default=list)
    market_implications = models.TextField(blank=True)
    epistemic_type = models.CharField(
        max_length=24, choices=EPISTEMIC_CHOICES, default="CONFIRMED_FACT"
    )
    analysis_version = models.CharField(max_length=24, default="v1.0-rule")
    is_demo_data = models.BooleanField(default=True)
    published_at = models.DateTimeField(db_index=True)
    retrieved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published_at"]

    def __str__(self) -> str:
        return f"{self.publisher}: {self.headline[:60]}"


class ArticleInstrumentLink(models.Model):
    article = models.ForeignKey(
        NewsArticle, on_delete=models.CASCADE, related_name="instrument_links"
    )
    instrument = models.ForeignKey(
        Instrument, on_delete=models.CASCADE, related_name="news_links"
    )
    relevance_score = models.DecimalField(max_digits=4, decimal_places=2, default=0.85)
    impact_hypothesis = models.TextField(blank=True)

    class Meta:
        unique_together = [("article", "instrument")]


class SentimentAnalysis(models.Model):
    LABEL_CHOICES = [
        ("POSITIVE", "Positive"),
        ("NEGATIVE", "Negative"),
        ("NEUTRAL", "Neutral"),
    ]

    article = models.OneToOneField(
        NewsArticle, on_delete=models.CASCADE, related_name="sentiment"
    )
    label = models.CharField(max_length=12, choices=LABEL_CHOICES, default="NEUTRAL")
    confidence = models.DecimalField(max_digits=4, decimal_places=2, default=0.65)
    earnings_effect = models.CharField(max_length=120, blank=True)
    valuation_effect = models.CharField(max_length=120, blank=True)
    macro_or_gold_effect = models.CharField(max_length=120, blank=True)
    rationale = models.TextField(blank=True)
