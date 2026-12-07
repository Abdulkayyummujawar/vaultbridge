"""Celery application and beat schedule."""

from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "vaultbridge",
    broker=settings.broker_url,
    backend=settings.result_backend,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    result_expires=3600,
    task_default_queue="vaultbridge",
    task_routes={
        "app.workers.tasks.assemble_upload": {"queue": "vaultbridge"},
        "app.workers.tasks.push_chunk": {"queue": "vaultbridge"},
        "app.workers.tasks.purge_expired_trash": {"queue": "vaultbridge"},
        "app.workers.tasks.sweep_stuck_uploads": {"queue": "vaultbridge"},
    },
    beat_schedule={
        "purge-expired-trash": {
            "task": "app.workers.tasks.purge_expired_trash",
            "schedule": crontab(minute=0, hour="*/6"),
        },
        "sweep-stuck-uploads": {
            "task": "app.workers.tasks.sweep_stuck_uploads",
            "schedule": crontab(minute=15),
        },
    },
)
