"""CreateCheckoutCase — orquesta las preferencias de Checkout Pro de MercadoPago.

Expone:
- execute: valida price > 0, crea la preferencia de MP, guarda el registro de
  pago y devuelve la URL ``init_point`` del checkout.
"""

from decimal import Decimal
from uuid import UUID

from src.billing.domain.constants.payments import PaymentStatus
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.entities.payments import PaymentEntity
from src.billing.domain.exceptions import PlanNotChangeableError
from src.billing.domain.repositories import (
    BackUrlsData,
    IPaymentGateway,
    IPaymentRepository,
    IPlanRepository,
    ISubscriptionRepository,
    ItemData,
)
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import NotFoundError


class CreateCheckoutCase:
    """Use case que crea una preferencia de Checkout Pro de MercadoPago.

    Envuelve el puerto IPaymentGateway con la lógica de negocio (validación de
    precio, creación del registro de pago) y devuelve la URL de checkout.
    """

    def __init__(
        self,
        uow: IUoW,
        gateway: IPaymentGateway,
        webhook_url: str,
    ) -> None:
        self.uow = uow
        self.gateway = gateway
        self.webhook_url = webhook_url

    async def execute(
        self,
        tenant_id: UUID,
        plan_type: PlanTypeEntity,
    ) -> str:
        """Crea una preferencia de Checkout Pro de MP para el tenant y el plan indicados.

        Carga el plan, valida que sea un plan pago (price > 0), arma el payload de
        la preferencia, delega en la pasarela, persiste un registro PaymentEntity
        en estado PENDING y devuelve la URL ``init_point`` del checkout.

        Args:
            tenant_id: El tenant que solicita el checkout.
            plan_type: El tipo de plan destino.

        Returns:
            La URL ``init_point`` de Checkout Pro de MercadoPago.

        Raises:
            PlanNotChangeableError: Si el plan es FREE, no tiene precio o no existe.
            NotFoundError: Si no existe una suscripción para el tenant.
        """
        async with self.uow as uow:
            plan_repo = uow.get_repository(IPlanRepository)
            subscription_repo = uow.get_repository(ISubscriptionRepository)
            payment_repo = uow.get_repository(IPaymentRepository)

            # Carga el plan desde el PlanRepository inyectado (datos semilla en memoria)
            plan = await plan_repo.get_by_plan_type(plan_type)
            if plan is None:
                raise PlanNotChangeableError(f"No existe el plan: {plan_type.value}")

            # GUARDIA: los planes FREE o de precio cero no se pueden comprar
            if plan.price_monthly is None or plan.price_monthly.amount <= Decimal("0"):
                raise PlanNotChangeableError("El plan FREE no se puede comprar")

            # Carga la suscripción para obtener el subscription_id del registro PaymentEntity
            subscription = await subscription_repo.get_current_by_tenant(tenant_id)
            if subscription is None:
                raise NotFoundError(f"No existe una suscripción para el tenant {tenant_id}")

            # Arma el payload de la preferencia de checkout
            item = ItemData(
                title=f"Plan {plan.name} - El Rodeo",
                quantity=1,
                unit_price=plan.price_monthly.amount,
                currency_id="ARS",
            )

            external_reference = f"{tenant_id}:{plan_type.value}"

            back_urls = BackUrlsData(
                success=self.webhook_url,
                failure=self.webhook_url,
                pending=self.webhook_url,
            )

            result = await self.gateway.create_preference(
                items=[item],
                back_urls=back_urls,
                notification_url=self.webhook_url,
                external_reference=external_reference,
            )

            # Persiste un registro de pago en estado PENDING
            payment = PaymentEntity(
                tenant_id=tenant_id,
                subscription_id=subscription.id,
                status=PaymentStatus.PENDING,
                amount=plan.price_monthly.amount,
                mp_preference_id=result.id,
                description=f"Plan {plan.name} - El Rodeo",
            )
            await payment_repo.create(payment)
            await uow.commit()

            return result.init_point
