from django.urls import path
from .views import ProfitLossCalculatorView

urlpatterns = [
    path("profit-loss/", ProfitLossCalculatorView.as_view(), name="calculator-profit-loss"),
]
