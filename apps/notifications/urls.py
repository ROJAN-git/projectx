from django.urls import path
from .views import AlertRuleDeleteView, AlertRuleListCreateView

urlpatterns = [
    path("", AlertRuleListCreateView.as_view(), name="alerts-list-create"),
    path("<int:pk>/", AlertRuleDeleteView.as_view(), name="alerts-delete"),
]
