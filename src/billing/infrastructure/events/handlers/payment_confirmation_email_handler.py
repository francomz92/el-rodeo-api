"""PaymentConfirmationEmailHandler — envía emails de confirmación de pago.

Recibe un evento de dominio ``PaymentReceived`` de un pago APPROVED y
envía un email de confirmación al owner del tenant a través de ``IEmailNotifier``.
"""

from src.auth.domain.entities._user_role import UserRole
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.common.application.ports.email_notifier import IEmailNotifier
from src.common.domain.events.base import DomainEvent
from src.common.utils import log
from src.common.utils.date_utils import get_current_datetime


class PaymentConfirmationEmailHandler:
    """Envía un email de confirmación cuando un pago se recibe y se aprueba.

    Resuelve el owner del tenant a través de ``IUserRepository`` y delega el envío del
    email a ``IEmailNotifier`` (que despacha a través de Celery).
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
        """Atiende un evento PaymentReceived.

        Resuelve el owner del tenant a través de IUserRepository y envía un
        email de confirmación. Captura todas las excepciones para que el
        dispatch del event bus nunca se caiga.
        """
        tenant_id = getattr(event, "tenant_id", None)
        if tenant_id is None:
            return

        # Resuelve el owner del tenant a través del repository
        owners, _total, _has_next = await self._user_repo.list(
            tenant_id=tenant_id,
            role=UserRole.OWNER,
            per_page=1,
        )
        if not owners:
            log.warning(
                "Owner not found for tenant {}, skipping confirmation email",
                tenant_id,
            )
            return

        owner = owners[0]
        amount = getattr(event, "amount", None)
        payment_date = getattr(event, "timestamp", get_current_datetime())
        plan_type = getattr(event, "plan_type", "N/A")
        next_billing = getattr(event, "next_billing_date", None)
        payment_id = getattr(event, "payment_id", "unknown")

        next_billing_str = next_billing.strftime("%d/%m/%Y") if next_billing else "N/A"
        invoice_link = f"https://app.elrodeo.com/facturas/{payment_id}"

        body = (
            f"Hola {owner.name},\n\n"
            f"Tu pago de ${amount} fue procesado exitosamente.\n\n"
            f"Detalle:\n"
            f"- Monto: ${amount}\n"
            f"- Fecha: {payment_date.strftime('%d/%m/%Y')}\n"
            f"- Plan: {plan_type}\n"
            f"- Próxima facturación: {next_billing_str}\n\n"
            f"Podés ver tu factura en: {invoice_link}\n\n"
            f"Gracias por confiar en El Rodeo.\n"
            f"El equipo de El Rodeo"
        )

        try:
            self._email_notifier.send(
                to=[owner.email],
                subject="Pago confirmado - El Rodeo",
                body=body,
            )
        except Exception:
            log.exception(
                "Failed to send confirmation email for payment {}",
                payment_id,
            )
