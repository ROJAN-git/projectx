from django.urls import path
from .views import (
    AIExplainerView,
    NewsDetailView,
    NewsListView,
    NewsSentimentSummaryView,
)

urlpatterns = [
    path("", NewsListView.as_view(), name="news-list"),
    path("sentiment/", NewsSentimentSummaryView.as_view(), name="news-sentiment"),
    path("explain/", AIExplainerView.as_view(), name="news-ai-explain"),
    path("<int:pk>/", NewsDetailView.as_view(), name="news-detail"),
]
