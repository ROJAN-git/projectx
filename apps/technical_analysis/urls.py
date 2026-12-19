from django.urls import path
from .views import OrderFlowDetailView, TechnicalIndicatorsView

urlpatterns = [
    path("<int:instrument_id>/", OrderFlowDetailView.as_view(), name="order-flow-detail"),
    path("<int:instrument_id>/technicals/", TechnicalIndicatorsView.as_view(), name="technical-indicators"),
]
