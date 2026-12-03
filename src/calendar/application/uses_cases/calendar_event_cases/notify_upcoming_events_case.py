"""NotifyUpcomingEventsCase — recordatorios por email de los eventos próximos del calendario.

Feature gate PRO (``odd/tasks/pro-feature-gate.md`` S1/S6/S9): los emails de
recordatorio son un efecto fuera de banda que nunca atraviesa una dependencia
HTTP, así que el gate vive aquí, en el case, que es el único punto de
aplicación. ``execute`` resuelve los entitlements del tenant **una sola vez**
(S6: se leen en tiempo de ejecución, nunca cacheados ni propagados desde un
request anterior) y evalúa ``calendar.write`` con el helper puro
``is_feature_entitled``.

Falla cerrado (S9): sin suscripción, una suscripción no activa, un
``calendar.write`` ausente o un ``calendar.write`` con ``enabled: false``
significan que el tenant se omite en silencio — no se lee ningún evento, no se
envía ningún email y nada queda marcado como notificado. Un error del reader se
registra y se descarta para que un batch siga notificando al resto de los
tenants; el ``try/except`` por tenant de la tarea Celery queda como la red de
seguridad externa para todo lo demás.

``tenant_id=None`` (la llamada sin alcance de "todos los tenants") a propósito
no pasa por el gate: los entitlements tienen alcance de tenant, así que no hay
tenant cuyo plan se pueda resolver. El llamador de producción nunca llega a ese
camino con una carga real — la tarea de beat se abre en abanico a una instancia
del case por cada tenant concreto, cada una con su propio gate — y el test de
contrato legacy fija el pass-through sin alcance.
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

#: Feature PRO que controla las escrituras del calendario y, con ellas, los emails de recordatorio (S1).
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
        """Devuelve True solo cuando el tenant puede escribir su calendario en este momento.

        Un fallo de resolución se registra y se trata como "sin entitlement", así
        que un tenant no puede abortar el batch (S9).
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
