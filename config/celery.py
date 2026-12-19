import os
from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("market_intelligence")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

app.conf.beat_schedule = {
    "refresh-market-snapshots-every-15-min": {
        "task": "apps.market_data.tasks.refresh_market_snapshots_task",
        "schedule": crontab(minute="*/15"),
    },
    "ingest-and-analyze-news-every-30-min": {
        "task": "apps.news.tasks.ingest_news_task",
        "schedule": crontab(minute="*/30"),
    },
    "evaluate-user-alerts-every-5-min": {
        "task": "apps.notifications.tasks.evaluate_alerts_task",
        "schedule": crontab(minute="*/5"),
    },
}
