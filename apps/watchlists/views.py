from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Watchlist, WatchlistItem
from .serializers import WatchlistItemSerializer, WatchlistSerializer


class WatchlistListCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        qs = Watchlist.objects.filter(user=request.user).prefetch_related(
            "items__instrument__exchange",
            "items__instrument__company",
            "items__instrument__quote",
        )
        return Response({"results": WatchlistSerializer(qs, many=True).data})

    def post(self, request):
        serializer = WatchlistSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        wl = serializer.save(user=request.user)
        return Response(WatchlistSerializer(wl).data, status=status.HTTP_201_CREATED)


class WatchlistItemCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        wl_id = request.data.get("watchlist")
        wl = get_object_or_404(Watchlist, pk=wl_id)
        if wl.user_id != request.user.id:
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
        serializer = WatchlistItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = serializer.save()
        return Response(WatchlistItemSerializer(item).data, status=status.HTTP_201_CREATED)


class WatchlistItemDeleteView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, pk: int):
        item = get_object_or_404(WatchlistItem, pk=pk)
        if item.watchlist.user_id != request.user.id:
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
        item.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
