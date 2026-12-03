import asyncio

from celery import Celery
from celery.signals import worker_process_init, worker_ready

from src.common.infrastructure.adapters.logger import configure_logger
from src.common.infrastructure.core import settings
from src.common.infrastructure.persistence.connections.db import worker_session_engine
from src.common.infrastructure.workers.cron_tasks_register import register_cron_tasks

app = Celery(
    broker=settings.BROKER_URL,
    backend=settings.RESULT_BACKEND_URL,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)


app.autodiscover_tasks(
    packages=[
        "src.common.infrastructure.workers.email_tasks",
        "src.common.infrastructure.workers.event_tasks",
        "src.calendar.infrastructure.workers.upcoming_events_tasks",
        "src.billing.infrastructure.workers._expire_trials_task",
        "src.billing.infrastructure.workers._monthly_billing_task",
        "src.billing.infrastructure.workers._reconcile_expired_subscriptions_task",
    ]
)

register_cron_tasks(app)


@worker_ready.connect
def _setup_worker_logging(**kwargs) -> None:
    """Configura el logging estructurado al arrancar el worker de Celery.

    Usa el mismo ``configure_logger()`` que la aplicación FastAPI, de modo que
    los logs de las tareas de Celery emplean el mismo formato (JSON o texto) y
    los mismos handlers. La señal ``WorkerReady`` se dispara una vez por proceso
    worker tras el fork, así que cada proceso hijo obtiene su propia
    configuración de Loguru.
    """
    configure_logger()


@worker_process_init.connect(weak=False)
def _setup_engine_recicle(**kwargs) -> None:
    asyncio.run(worker_session_engine.dispose())
