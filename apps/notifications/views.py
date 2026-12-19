from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AlertHistory, AlertRule
from .serializers import AlertHistorySerializer, AlertRuleSerializer
from .tasks import evaluate_single_rule


class AlertRuleListCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        rules = AlertRule.objects.select_related("instrument", "instrument__exchange").filter(
            user=request.user
        )
        history = AlertHistory.objects.filter(user=request.user)[:30]
        return Response(
            {
                "rules": AlertRuleSerializer(rules, many=True).data,
                "history": AlertHistorySerializer(history, many=True).data,
            }
        )

    def post(self, request):
        serializer = AlertRuleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rule = serializer.save(user=request.user)
        evaluate_single_rule(rule)
        return Response(AlertRuleSerializer(rule).data, status=status.HTTP_201_CREATED)


class AlertRuleDeleteView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, pk: int):
        rule = get_object_or_404(AlertRule, pk=pk)
        if rule.user_id != request.user.id:
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
        rule.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
