import logging
from celery import shared_task
from django.utils import timezone
from apps.market_data.models import DataIngestionLog, Instrument
from apps.market_data.providers.registry import ProviderRegistry

logger = logging.getLogger(__name__)


@shared_task
def refresh_market_snapshots_task() -> dict:
    """Refresh quotes through configured providers with demo fallback logging."""
    registry = ProviderRegistry()
    refreshed = 0
    for inst in Instrument.objects.select_related("exchange").filter(is_active=True)[:20]:
        try:
            registry.get_quote(inst.symbol, inst.exchange.code)
            refreshed += 1
        except Exception as exc:
            logger.warning("Snapshot refresh skipped for %s: %s", inst, exc)
    DataIngestionLog.objects.create(
        provider_name="celery_scheduler",
        endpoint="refresh_market_snapshots_task",
        status="SUCCESS",
        records_processed=refreshed,
        latency_ms=0,
        message=f"Completed scheduled refresh at {timezone.now().isoformat()}",
    )
    return {"refreshed": refreshed}
