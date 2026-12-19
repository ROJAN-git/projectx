import csv
import io
from datetime import datetime
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.market_data.models import Instrument
from .models import Portfolio, PortfolioTransaction
from .serializers import PortfolioSerializer, PortfolioTransactionSerializer
from .services import calculate_profit_loss_scenario, compute_portfolio_summary


class PortfolioListCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        portfolios = Portfolio.objects.filter(user=request.user)
        return Response({"results": PortfolioSerializer(portfolios, many=True).data})

    def post(self, request):
        serializer = PortfolioSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        portfolio = serializer.save(user=request.user)
        return Response(PortfolioSerializer(portfolio).data, status=status.HTTP_201_CREATED)


class PortfolioDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def _get_owned(self, request, pk: int) -> Portfolio:
        portfolio = get_object_or_404(Portfolio, pk=pk)
        if portfolio.user_id != request.user.id:
            self.permission_denied(request, message="You do not own this portfolio.")
        return portfolio

    def get(self, request, pk: int):
        portfolio = self._get_owned(request, pk)
        summary = compute_portfolio_summary(portfolio)
        txs = PortfolioTransaction.objects.filter(portfolio=portfolio).select_related(
            "instrument", "instrument__exchange"
        ).order_by("-tx_date", "-id")
        return Response(
            {
                "portfolio": PortfolioSerializer(portfolio).data,
                "summary": summary,
                "transactions": PortfolioTransactionSerializer(txs, many=True).data,
            }
        )

    def delete(self, request, pk: int):
        portfolio = self._get_owned(request, pk)
        portfolio.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PortfolioPerformanceView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        portfolio_id = request.query_params.get("portfolio_id")
        if portfolio_id:
            portfolio = get_object_or_404(Portfolio, pk=portfolio_id)
            if portfolio.user_id != request.user.id:
                return Response(
                    {"detail": "You do not own this portfolio."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            return Response(compute_portfolio_summary(portfolio))

        portfolios = Portfolio.objects.filter(user=request.user)
        if not portfolios.exists():
            return Response({"portfolios": [], "detail": "No portfolios created yet."})
        return Response(
            {
                "portfolios": [compute_portfolio_summary(p) for p in portfolios],
            }
        )


class PortfolioTransactionCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        portfolio_id = request.data.get("portfolio")
        portfolio = get_object_or_404(Portfolio, pk=portfolio_id)
        if portfolio.user_id != request.user.id:
            return Response(
                {"detail": "Cannot record transactions into another user's portfolio."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = PortfolioTransactionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tx = serializer.save()
        return Response(PortfolioTransactionSerializer(tx).data, status=status.HTTP_201_CREATED)


class PortfolioCSVExportView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk: int):
        portfolio = get_object_or_404(Portfolio, pk=pk)
        if portfolio.user_id != request.user.id:
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)

        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="portfolio_{portfolio.id}_txs.csv"'
        writer = csv.writer(response)
        writer.writerow(["tx_date", "tx_type", "exchange", "symbol", "quantity", "price", "fees", "taxes", "amount", "currency", "notes"])
        for tx in portfolio.transactions.select_related("instrument", "instrument__exchange").all():
            writer.writerow(
                [
                    tx.tx_date,
                    tx.tx_type,
                    tx.instrument.exchange.code if tx.instrument else "",
                    tx.instrument.symbol if tx.instrument else "",
                    tx.quantity,
                    tx.price,
                    tx.fees,
                    tx.taxes,
                    tx.amount,
                    tx.currency,
                    tx.notes,
                ]
            )
        return response


class PortfolioCSVImportView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        portfolio = get_object_or_404(Portfolio, pk=pk)
        if portfolio.user_id != request.user.id:
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)

        csv_text = request.data.get("csv_content")
        if not csv_text and "file" in request.FILES:
            csv_text = request.FILES["file"].read().decode("utf-8")
        if not csv_text:
            return Response({"detail": "Provide csv_content or file."}, status=status.HTTP_400_BAD_REQUEST)

        reader = csv.DictReader(io.StringIO(csv_text))
        created = 0
        errors = []
        for idx, row in enumerate(reader, start=2):
            try:
                tx_type = row["tx_type"].strip().upper()
                tx_date = datetime.strptime(row["tx_date"].strip(), "%Y-%m-%d").date()
                inst = None
                if tx_type in {"BUY", "SELL", "DIVIDEND"} and row.get("symbol"):
                    ex_code = (row.get("exchange") or "").strip().upper()
                    qs = Instrument.objects.filter(symbol__iexact=row["symbol"].strip())
                    if ex_code:
                        qs = qs.filter(exchange__code=ex_code)
                    inst = qs.first()
                    if not inst and tx_type in {"BUY", "SELL"}:
                        raise ValueError(f"Instrument {ex_code}:{row.get('symbol')} not found.")

                PortfolioTransaction.objects.create(
                    portfolio=portfolio,
                    instrument=inst,
                    tx_type=tx_type,
                    tx_date=tx_date,
                    quantity=float(row.get("quantity") or 0),
                    price=float(row.get("price") or 0),
                    fees=float(row.get("fees") or 0),
                    taxes=float(row.get("taxes") or 0),
                    amount=float(row.get("amount") or 0),
                    currency=(row.get("currency") or portfolio.base_currency).strip().upper(),
                    notes=(row.get("notes") or "")[:255],
                )
                created += 1
            except Exception as exc:
                errors.append(f"Row {idx}: {exc}")

        return Response({"imported": created, "errors": errors})


class ProfitLossCalculatorView(APIView):
    """Interactive profit, loss, break-even, and scenario calculator."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        try:
            result = calculate_profit_loss_scenario(request.data)
            return Response(result)
        except (KeyError, ValueError, TypeError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
