from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.fundamentals.ratios import compute_instrument_ratios
from apps.gold.models import GoldObservation
from apps.market_data.models import Instrument
from .analyzer import explain_financial_query
from .models import NewsArticle, SentimentAnalysis
from .serializers import NewsArticleSerializer


class NewsListView(APIView):
    def get(self, request):
        qs = NewsArticle.objects.select_related("sentiment").prefetch_related(
            "instrument_links__instrument__exchange"
        )
        market = request.query_params.get("market")
        if market:
            qs = qs.filter(market_scope__iexact=market)
        sector = request.query_params.get("sector")
        if sector:
            qs = qs.filter(sector__icontains=sector)
        sentiment = request.query_params.get("sentiment")
        if sentiment:
            qs = qs.filter(sentiment__label__iexact=sentiment)
        topic = request.query_params.get("topic")
        if topic:
            qs = qs.filter(topic__icontains=topic)
        publisher = request.query_params.get("source")
        if publisher:
            qs = qs.filter(publisher__icontains=publisher)
        instrument_id = request.query_params.get("instrument_id")
        if instrument_id:
            qs = qs.filter(instrument_links__instrument_id=instrument_id)

        qs = qs.distinct()[:50]
        return Response({"count": len(qs), "results": NewsArticleSerializer(qs, many=True).data})


class NewsDetailView(APIView):
    def get(self, request, pk: int):
        article = get_object_or_404(
            NewsArticle.objects.select_related("sentiment").prefetch_related(
                "instrument_links__instrument__exchange"
            ),
            pk=pk,
        )
        related = NewsArticle.objects.filter(
            market_scope=article.market_scope
        ).exclude(pk=article.pk)[:4]
        data = NewsArticleSerializer(article).data
        data["related_articles"] = NewsArticleSerializer(related, many=True).data
        return Response(data)


class NewsSentimentSummaryView(APIView):
    def get(self, request):
        breakdown = list(
            SentimentAnalysis.objects.values("label").annotate(count=Count("id"))
        )
        by_market = list(
            NewsArticle.objects.values("market_scope", "sentiment__label").annotate(
                count=Count("id")
            )
        )
        return Response(
            {
                "overall_breakdown": breakdown,
                "by_market_and_sentiment": by_market,
                "note": "Sentiment reflects automated classification of headlines/summaries; it does not prove price direction.",
            }
        )


class AIExplainerView(APIView):
    def post(self, request):
        question = (request.data.get("question") or "").strip()
        if not question:
            return Response(
                {"detail": "question is required."}, status=status.HTTP_400_BAD_REQUEST
            )
        instrument_id = request.data.get("instrument_id")
        context: dict = {"citations": []}

        if instrument_id:
            inst = Instrument.objects.select_related("exchange", "company", "quote").filter(
                pk=instrument_id
            ).first()
            if inst and hasattr(inst, "quote"):
                q = inst.quote
                context["instrument"] = {
                    "display_name": inst.display_name,
                    "symbol": inst.symbol,
                    "exchange": inst.exchange.code,
                    "currency": inst.currency,
                    "price": float(q.price),
                    "change_pct": float(q.change_pct),
                    "source": q.source,
                    "as_of": q.as_of.isoformat(),
                }
                context["citations"].append(
                    f"{inst.exchange.code}:{inst.symbol} Quote ({q.source}, {q.as_of.date()})"
                )
                ratios = compute_instrument_ratios(inst)
                if ratios.get("available"):
                    rmap = {r["key"]: r["display_value"] for r in ratios["ratios"]}
                    rmap["period_label"] = ratios["period_label"]
                    context["ratios"] = rmap
                    context["citations"].append(
                        f"Financial Statements {ratios['period_label']} ({ratios['source']})"
                    )
                links = inst.news_links.select_related("article", "article__sentiment")[:3]
                context["recent_headlines"] = [
                    {
                        "headline": lk.article.headline,
                        "publisher": lk.article.publisher,
                        "sentiment": lk.article.sentiment.label
                        if hasattr(lk.article, "sentiment")
                        else "NEUTRAL",
                    }
                    for lk in links
                ]
                for lk in links:
                    context["citations"].append(
                        f"{lk.article.publisher}: {lk.article.headline[:50]}..."
                    )

        gold = GoldObservation.objects.order_by("-date").first()
        if gold:
            context["gold"] = {
                "city": gold.city,
                "domestic_24k_per_10g_inr": float(gold.domestic_24k_per_10g_inr),
                "intl_spot_usd_per_oz": float(gold.intl_spot_usd_per_oz),
                "usd_inr_rate": float(gold.usd_inr_rate),
            }
            context["citations"].append(f"Gold Observation {gold.city} ({gold.source}, {gold.date})")

        return Response(explain_financial_query(question, context))
