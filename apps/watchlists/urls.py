from django.urls import path
from .views import (
    WatchlistItemCreateView,
    WatchlistItemDeleteView,
    WatchlistListCreateView,
)

urlpatterns = [
    path("", WatchlistListCreateView.as_view(), name="watchlist-list-create"),
    path("items/", WatchlistItemCreateView.as_view(), name="watchlist-item-create"),
    path("items/<int:pk>/", WatchlistItemDeleteView.as_view(), name="watchlist-item-delete"),
]
