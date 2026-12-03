import asyncio
from uuid import UUID

from celery import Task, shared_task

from src.auth.domain.repositories.tenant_repository_port import ITenantRepository
from src.billing.application.ports.tenant_entitlements import ITenantEntitlementsReader
from src.calendar.application.services.notifications.calendar_events_reminder_service import CalendarEventsReminderService
from src.calendar.application.uses_cases.calendar_event_cases.notify_upcoming_events_case import (
    NotifyUpcomingEventsCase,
)
from src.common.infrastructure.adapters.workers.email_workers import EmailNotifier
from src.common.infrastructure.persistence.connections.db import WorkerSessionMaker
from src.common.infrastructure.persistence.uow import UnitOfWork
from src.common.utils import log


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def notify_upcoming_events(self: Task, tenant_id: str | None = None) -> None:
    """Notifica a los usuarios los eventos próximos del calendario.

    Cuando se recibe tenant_id: acota la notificación a ese tenant.
    Cuando tenant_id es None (corrida de Celery Beat del calendario): recorre todos los tenants.

    Args:
        tenant_id: String UUID opcional que identifica a un único tenant.
                   Cuando es None, se procesan todos los tenants.
    """
    log.info(
        "notify_upcoming_events called",
        tenant_id=tenant_id or "all-tenants",
    )

    async def _run_single_tenant(tid: UUID | None) -> None:
        async with UnitOfWork(session=WorkerSessionMaker(), tenant_id=tid) as uow:
            # El case es el único punto de aplicación del feature gate PRO
            # (odd/tasks/pro-feature-gate.md S1/S6/S9), así que recibe el
            # reader de entitlements de la unidad de trabajo de este tenant.
            entitlements_reader: ITenantEntitlementsReader = uow.get_repository(ITenantEntitlementsReader)
            case = NotifyUpcomingEventsCase(
                uow=uow,
                notifier=EmailNotifier(),
                service=CalendarEventsReminderService(),
                entitlements_reader=entitlements_reader,
            )
            await case.execute(tenant_id=tid)

    async def _run_all_tenants() -> None:
        """Recorre todos los tenants y procesa cada uno."""

        async with UnitOfWork(session=WorkerSessionMaker(), bypass_filter=True) as uow:
            tenant_repo: ITenantRepository = uow.get_repository(ITenantRepository)
            tenants = await tenant_repo.list_all()
            tenant_ids = [t.id for t in tenants]

        if not tenant_ids:
            log.warning("No tenants found — skipping upcoming events notification")
            return

        for tid in tenant_ids:
            log.info("Processing tenant", tenant_id=str(tid))
            try:
                await _run_single_tenant(tid)
            except Exception:
                log.exception("Failed to process tenant %s", tid)

    try:
        if tenant_id is not None:
            asyncio.run(_run_single_tenant(UUID(tenant_id)))
        else:
            asyncio.run(_run_all_tenants())
    except Exception as exc:
        log.exception("notify_upcoming_events failed")
        raise self.retry(exc=exc)
