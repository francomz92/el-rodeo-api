"""HandleIpnCase — procesa las notificaciones IPN de MercadoPago.

Valida la x-signature y luego despacha la notificación al case del topic
correspondiente. Cada llamada a ``execute`` crea su propia ``UnitOfWork`` con una
sesión de base nueva (a través de los case handlers), así que puede ejecutarse de
forma segura como tarea en segundo plano.

La validación de firma FALLA ABIERTA cuando no hay un secreto de webhook
configurado: con un ``webhook_secret`` vacío, tanto ``validate_signature`` como
``execute`` aceptan la notificación sin verificar ``x-signature``. Esto es
deliberado (el desarrollo y las pruebas corren sin un secreto de MP) y no debe
asumirse en producción, donde ``MP_WEBHOOK_SECRET`` tiene que estar definido —
documentado según F2-5 map #19 (odd/tasks/billing-refactor.md); el comportamiento
en tiempo de ejecución no cambia en esta fase.
"""

from src.billing.application.ports.payment_event_bus_factory import (
    IPaymentEventBusFactory,
)
from src.billing.application.uses_cases.webhook_cases.handle_authorized_payment_case import (
    HandleAuthorizedPaymentCase,
)
from src.billing.application.uses_cases.webhook_cases.handle_payment_notification_case import (
    HandlePaymentNotificationCase,
)
from src.billing.application.uses_cases.webhook_cases.handle_preapproval_case import (
    HandlePreapprovalCase,
)
from src.billing.domain.exceptions import PaymentGatewayError
from src.billing.domain.repositories import IPaymentGateway, IPlanRepository
from src.common.application.ports.uow import IUoW, IUoWFactory
from src.common.domain.ports.event_bus import IEventBus
from src.common.utils import log


class HandleIpnCase:
    """Procesa las notificaciones de webhook IPN de MercadoPago.

    Valida la x-signature, obtiene los detalles del pago desde MP, persiste el
    registro de pago con idempotencia y transiciona la suscripción asociada. Ante
    un APPROVED, emite un evento de dominio ``PaymentReceived``.

    Cada llamada a ``execute`` crea su propia ``UnitOfWork`` con una sesión de
    base nueva, así que puede ejecutarse de forma segura como tarea en segundo
    plano.

    Nota de seguridad (falla abierta, F2-5 map #19): cuando ``webhook_secret``
    está vacío, la verificación de x-signature se OMITE por completo — los
    requests se aceptan sin verificar. Configurar ``MP_WEBHOOK_SECRET`` es lo que
    activa la validación; el comportamiento se mantiene igual a propósito en
    esta fase.
    """

    def __init__(
        self,
        gateway: IPaymentGateway,
        plan_repo: IPlanRepository,
        uow_factory: IUoWFactory,
        event_bus_factory: IPaymentEventBusFactory,
        webhook_secret: str,
    ) -> None:
        self.gateway = gateway
        self.webhook_secret = webhook_secret
        self.plan_repo = plan_repo
        self.uow_factory = uow_factory
        self.event_bus_factory = event_bus_factory
        self._handle_preapproval_case = HandlePreapprovalCase(
            gateway=self.gateway,
            uow_factory=self.uow_factory,
        )
        self._handle_payment_notification_case = HandlePaymentNotificationCase(
            gateway=self.gateway,
            plan_repo=self.plan_repo,
            uow_factory=self.uow_factory,
            build_event_bus=self._build_event_bus,
        )
        self._handle_authorized_payment_case = HandleAuthorizedPaymentCase(
            gateway=self.gateway,
            uow_factory=self.uow_factory,
            build_event_bus=self._build_event_bus,
        )

    def validate_signature(
        self,
        x_signature: str,
        x_request_id: str,
        data_id: str,
    ) -> bool:
        """Valida de forma sincrónica una x-signature de MercadoPago.

        Devuelve ``True`` si es válida y ``False`` en caso contrario.
        Pensada para que la use el router del webhook **antes** de lanzar la
        tarea asíncrona en segundo plano (defensa en profundidad).

        Falla abierta (F2-5 map #19): cuando el secreto de webhook configurado
        está vacío, devuelve ``True`` sin inspeccionar la firma en absoluto — un
        ``MP_WEBHOOK_SECRET`` sin definir desactiva la verificación.
        """
        secret = self.webhook_secret
        if not secret:
            return True
        return self.gateway.validate_signature(
            x_signature=x_signature,
            x_request_id=x_request_id,
            data_id=data_id,
            secret=secret,
        )

    async def execute(
        self,
        topic: str,
        id: str,
        x_signature: str,
        x_request_id: str,
    ) -> None:
        """Procesa una notificación IPN de MercadoPago.

        Crea su propia ``UnitOfWork`` con una sesión de base nueva, así que el
        método puede ejecutarse de forma segura como tarea en segundo plano
        (fuera del ciclo de vida del request de FastAPI).

        Args:
            topic: El topic de la notificación (por ejemplo, "payment").
            id: El ID del recurso en MP.
            x_signature: El header x-signature para la validación.
            x_request_id: El header x-request-id para la validación.

        Raises:
            PaymentGatewayError: Si falla la validación de x-signature o no se
                puede resolver el tenant/suscripción.

        Nota de seguridad (falla abierta, F2-5 map #19): la x-signature solo se
        verifica cuando ``webhook_secret`` no está vacío; con un secreto vacío la
        verificación se omite y la notificación se procesa sin verificar.
        """
        secret = self.webhook_secret
        if secret:
            valid = self.gateway.validate_signature(
                x_signature=x_signature,
                x_request_id=x_request_id,
                data_id=id,
                secret=secret,
            )
            if not valid:
                raise PaymentGatewayError(
                    message="Firma x-signature del webhook no válida",
                    status_code=401,
                )

        if topic == "payment":
            await self._handle_payment_notification_case.execute(id)
        elif topic == "merchant_order":
            pass
        elif topic == "subscription_preapproval":
            await self._handle_preapproval_case.execute(id)
        elif topic == "subscription_authorized_payment":
            await self._handle_authorized_payment_case.execute(id)
        else:
            log.warning("Unsupported IPN topic ignored: {}", topic)

    def _build_event_bus(self, uow: IUoW) -> IEventBus:
        """Construye el bus de eventos para *uow* a través de la fábrica configurada."""
        return self.event_bus_factory.build(uow)
