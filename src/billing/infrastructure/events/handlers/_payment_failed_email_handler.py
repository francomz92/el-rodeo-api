"""PaymentFailedEmailHandler — envía emails de notificación de cobro fallido.

Recibe un evento de dominio ``PaymentFailed`` de un pago REJECTED/CANCELLED/
REFUNDED/CHARGED_BACK y envía un email de notificación de cobro fallido
a todos los usuarios ADMIN y OWNER del tenant.

El handler consulta los usuarios ADMIN y OWNER por separado (el repository
solo acepta un único rol), deduplica por ID de usuario y envía un
email por usuario único. Las excepciones se capturan y se registran para que el
dispatch del event bus nunca se caiga.
"""

from datetime import datetime

from src.auth.domain.entities._user_role import UserRole
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.common.application.ports.email_notifier import IEmailNotifier
from src.common.domain.events.base import DomainEvent
from src.common.utils import log
from src.common.utils.date_utils import get_current_datetime


class PaymentFailedEmailHandler:
    """Envía un email de notificación de cobro fallido cuando un pago falla.

    Resuelve los usuarios ADMIN y OWNER a través de ``IUserRepository`` (dos llamadas,
    deduplicadas por ID de usuario) y delega el envío del email a
    ``IEmailNotifier`` (que despacha a través de Celery con reintentos).
    Las excepciones se capturan y se registran para que el dispatch nunca se caiga.
    """

    def __init__(
        self,
        user_repo: IUserRepository,
        email_notifier: IEmailNotifier,
    ) -> None:
        self._user_repo = user_repo
        self._email_notifier = email_notifier

    async def __call__(self, event: DomainEvent) -> None:
        """Atiende un evento PaymentFailed.

        Consulta los usuarios ADMIN y OWNER, deduplica por ID y envía
        un email de cobro fallido a cada usuario único. Todas las excepciones se
        capturan y se registran.
        """
        tenant_id = getattr(event, "tenant_id", None)
        if tenant_id is None:
            return

        # Recolecta los destinatarios de ambos roles, ADMIN y OWNER
        seen_user_ids: set = set()
        recipients: list = []

        for role in (UserRole.ADMIN, UserRole.OWNER):
            page = 1
            while True:
                users, _total, has_next = await self._user_repo.list(
                    tenant_id=tenant_id,
                    role=role,
                    per_page=50,
                    page=page,
                )
                for user in users:
                    if user.id not in seen_user_ids:
                        seen_user_ids.add(user.id)
                        recipients.append(user)
                if not has_next:
                    break
                page += 1

        if not recipients:
            log.warning(
                "No ADMIN or OWNER users found for tenant {}, skipping dunning email",
                tenant_id,
            )
            return

        amount = getattr(event, "amount", None)
        failure_reason = getattr(event, "failure_reason", None)
        occurred_at = getattr(event, "occurred_at", get_current_datetime())
        payment_id = getattr(event, "payment_id", "unknown")

        date_str = occurred_at.strftime("%d/%m/%Y") if isinstance(occurred_at, datetime) else str(occurred_at)
        amount_str = f"${amount}" if amount is not None else "N/A"
        reason_str = f"Motivo: {failure_reason}.\n" if failure_reason else ""

        subject = "Pago rechazado — El Rodeo"

        for recipient in recipients:
            body = (
                f"Hola {recipient.name},\n\n"
                f"El pago de tu suscripción en El Rodeo fue rechazado.\n\n"
                f"Detalle:\n"
                f"- Monto: {amount_str}\n"
                f"- Fecha: {date_str}\n"
                f"{reason_str}"
                f"- Estado de la suscripción: PAST_DUE (vencida)\n\n"
                f"Tu suscripción se encuentra PAST_DUE. Para evitar la interrupción del servicio, "
                f"por favor actualizá tu método de pago ingresando a la aplicación.\n\n"
                f"Podés actualizar tu método de pago en:\n"
                f"https://app.elrodeo.com/configuracion/pago\n\n"
                f"Si ya realizaste el pago, por favor ignorá este mensaje.\n\n"
                f"El equipo de El Rodeo"
            )

            try:
                self._email_notifier.send(
                    to=[recipient.email],
                    subject=subject,
                    body=body,
                )
            except Exception:
                log.exception(
                    "Failed to send dunning email for payment {} to {}",
                    payment_id,
                    recipient.email,
                )
