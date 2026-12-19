from django.urls import re_path
from .consumers import MarketQuoteConsumer, MarketStreamConsumer

websocket_urlpatterns = [
    re_path(r"ws/market-stream/$", MarketStreamConsumer.as_asgi()),
    re_path(r"ws/quotes/(?P<symbol>[^/]+)/$", MarketQuoteConsumer.as_asgi()),
]
