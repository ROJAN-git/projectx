from datetime import timedelta
import logging
from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from apps.gold.models import GoldObservation
from .models import AlertHistory, AlertRule

logger = logging.getLogger(__name__)


def evaluate_single_rule(rule: AlertRule) -> AlertHistory | None:
    """Evaluate one alert rule with cooldown deduplication and safe email guards."""
    now = timezone.now()
    if rule.last_triggered_at and (now - rule.last_triggered_at) < timedelta(
        minutes=rule.cooldown_minutes
    ):
        return None

    triggered_msg = None
    if rule.rule_type in {"PRICE_ABOVE", "PRICE_BELOW", "PCT_MOVE", "VOLUME_SPIKE"} and rule.instrument:
        quote = getattr(rule.instrument, "quote", None)
        if not quote:
            return None
        px = float(quote.price)
        thr = float(rule.threshold_value)
        if rule.rule_type == "PRICE_ABOVE" and px >= thr:
            triggered_msg = f"{rule.instrument.exchange.code}:{rule.instrument.symbol} reached {px:.2f} >= {thr:.2f}."
        elif rule.rule_type == "PRICE_BELOW" and px <= thr:
            triggered_msg = f"{rule.instrument.exchange.code}:{rule.instrument.symbol} moved to {px:.2f} <= {thr:.2f}."
        elif rule.rule_type == "PCT_MOVE" and abs(float(quote.change_pct)) >= thr:
            triggered_msg = f"{rule.instrument.exchange.code}:{rule.instrument.symbol} moved {float(quote.change_pct):+.2f}% (threshold {thr:.2f}%)."
        elif rule.rule_type == "VOLUME_SPIKE" and quote.avg_volume_30d > 0:
            ratio = quote.volume / quote.avg_volume_30d
            if ratio >= thr:
                triggered_msg = f"{rule.instrument.symbol} volume spike {ratio:.2f}x 30D average."
    elif rule.rule_type == "GOLD_ABOVE_10G":
        gold = GoldObservation.objects.order_by("-date").first()
        if gold and float(gold.domestic_24k_per_10g_inr) >= float(rule.threshold_value):
            triggered_msg = f"India 24K Gold ({gold.city}) at ₹{gold.domestic_24k_per_10g_inr}/10g >= ₹{rule.threshold_value}."

    if not triggered_msg:
        return None

    dedup_key = f"{rule.id}:{now.strftime('%Y-%m-%d-%H')}"
    if AlertHistory.objects.filter(rule=rule, dedup_key=dedup_key).exists():
        return None

    email_sent = False
    can_email = (
        rule.notify_email
        and not getattr(settings, "DEMO_MODE", True)
        and bool(getattr(settings, "EMAIL_HOST", ""))
        and bool(rule.user.email)
    )
    if can_email:
        try:
            send_mail(
                subject="ArthaPulse Market Alert",
                message=triggered_msg,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[rule.user.email],
                fail_silently=True,
            )
            email_sent = True
        except Exception as exc:
            logger.warning("Alert email skipped: %s", exc)

    rule.last_triggered_at = now
    rule.save(update_fields=["last_triggered_at"])
    return AlertHistory.objects.create(
        rule=rule,
        user=rule.user,
        message=triggered_msg,
        dedup_key=dedup_key,
        email_sent=email_sent,
    )


@shared_task
def evaluate_alerts_task() -> dict:
    triggered = 0
    for rule in AlertRule.objects.select_related(
        "user", "instrument", "instrument__exchange", "instrument__quote"
    ).filter(is_active=True):
        if evaluate_single_rule(rule):
            triggered += 1
    return {"alerts_triggered": triggered}
