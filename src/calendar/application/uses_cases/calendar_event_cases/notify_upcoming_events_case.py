"""NotifyUpcomingEventsCase — email reminders for upcoming calendar events.

PRO feature gate (``odd/tasks/pro-feature-gate.md`` S1/S6/S9): reminder emails
are an out-of-band effect that never traverses an HTTP dependency, so the gate
lives here, in the case, which is the single enforcement point. ``execute``
resolves the tenant's entitlements **once** (S6: read at run time, never cached
nor propagated from a previous request) and evaluates ``calendar.write`` with the
pure helper ``is_feature_entitled``.

It fails closed (S9): no subscription, a non-active subscription, an absent
``calendar.write`` or ``calendar.write`` with ``enabled: false`` all mean the
tenant is skipped silently — no event is read, no email is sent and nothing is
marked as notified. A reader error is logged and swallowed so a batch run keeps
notifying the remaining tenants; the Celery task's per-tenant ``try/except``
stays as the outer safety net for everything else.

``tenant_id=None`` (the unscoped "all tenants" call) is deliberately not gated:
entitlements are tenant-scoped, so there is no tenant whose plan could be
resolved. The production caller never reaches that path with a real workload —
the beat task fans out to one case instance per concrete tenant, each of them
gated individually — and the legacy contract test pins the unscoped
pass-through.
"""

from uuid import UUID

from src.billing.application.ports.tenant_entitlements import (
    ITenantEntitlementsReader,
    is_feature_entitled,
)
from src.calendar.application.services.notifications.calendar_events_reminder_service import CalendarEventsReminderService
from src.calendar.domain.repositories.calendar_events_repository_port import ICalendarEventRepository
from src.calendar.domain.repositories.calendar_user_projection_port import ICalendarUserProjectionReader
from src.common.application.ports.email_notifier import IEmailNotifier
from src.common.application.ports.uow import IUoW
from src.common.utils import log

#: PRO feature that gates calendar writes and, with them, the reminder emails (S1).
CALENDAR_WRITE_FEATURE = "calendar.write"


class NotifyUpcomingEventsCase:
    def __init__(
        self,
        uow: IUoW,
        service: CalendarEventsReminderService,
        notifier: IEmailNotifier,
        entitlements_reader: ITenantEntitlementsReader,
    ):
        self.uow = uow
        self.service = service
        self.notifier = notifier
        self.entitlements_reader = entitlements_reader

    async def _is_calendar_write_entitled(self, tenant_id: UUID) -> bool:
        """Return True only when the tenant may write its calendar right now.

        A resolution failure is logged and treated as "not entitled", so one
        tenant cannot abort the batch (S9).
        """
        try:
            entitlements = await self.entitlements_reader.get_entitlements_for_tenant(tenant_id)
        except Exception:
            log.exception(
                "notify_upcoming_events — could not resolve entitlements, skipping tenant",
                tenant_id=str(tenant_id),
            )
            return False
        entitled = is_feature_entitled(entitlements, CALENDAR_WRITE_FEATURE)
        if not entitled:
            log.info(
                "notify_upcoming_events — tenant is not entitled to calendar.write, skipping",
                tenant_id=str(tenant_id),
            )
        return entitled

    async def execute(self, tenant_id: UUID | None = None) -> None:
        async with self.uow as uow:
            if tenant_id is not None and not await self._is_calendar_write_entitled(tenant_id):
                return
            repository = uow.get_repository(ICalendarEventRepository)
            user_reader = uow.get_repository(ICalendarUserProjectionReader)
            pending_events = await self.service.get_pending_events(
                repository=repository,
                user_reader=user_reader,
                tenant_id=tenant_id,
            )
            self.service.send_reminder(self.notifier, pending_events)
            for event in pending_events:
                await repository.mark_as_notified(event.event_id)
