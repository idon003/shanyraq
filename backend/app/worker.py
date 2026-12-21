"""Background worker. Run with: celery -A app.worker worker --beat --loglevel=info"""

import asyncio

from celery import Celery
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.notifications import deliver_pending
from app.sla import escalate_overdue

SEND_EVERY_SECONDS = 10
CHECK_SLA_EVERY_SECONDS = 60

celery_app = Celery("shanyraq", broker=settings.redis_url)
celery_app.conf.task_ignore_result = True
celery_app.conf.beat_schedule = {
    "send-notifications": {
        "task": "app.worker.send_notifications",
        "schedule": SEND_EVERY_SECONDS,
        # drop the run if no worker picked it up in time, so they do not pile up
        "options": {"expires": SEND_EVERY_SECONDS},
    },
    "escalate-overdue": {
        "task": "app.worker.check_sla",
        "schedule": CHECK_SLA_EVERY_SECONDS,
        "options": {"expires": CHECK_SLA_EVERY_SECONDS},
    },
}


async def _run(job) -> int:
    # Each task run has its own event loop, so it needs its own connections.
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            return await job(session)
    finally:
        await engine.dispose()


@celery_app.task(name="app.worker.send_notifications")
def send_notifications() -> int:
    return asyncio.run(_run(deliver_pending))


@celery_app.task(name="app.worker.check_sla")
def check_sla() -> int:
    return asyncio.run(_run(escalate_overdue))
