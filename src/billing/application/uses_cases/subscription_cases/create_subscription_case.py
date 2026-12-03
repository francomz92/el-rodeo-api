"""CreateSubscriptionCase — crea una suscripción de MP con cobro recurrente automático."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.exceptions import PlanNotChangeableError
from src.billing.domain.repositories import (
    AutoRecurringData,
    IPaymentGateway,
    IPlanRepository,
    ISubscriptionRepository,
    SubscriptionResult,
)
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import DuplicatedError, NotFoundError
from src.common.utils.date_utils import get_current_datetime


class CreateSubscriptionCase:
    """Use case que crea una suscripción de MP con cobro recurrente automático.

    Valida que el plan sea pago, verifica que no exista una suscripción activa
    gestionada por MP, llama a la pasarela para crear la suscripción y actualiza
    el registro local de la suscripción.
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
        card_token_id: str,
        payer_email: str,
    ) -> SubscriptionEntity:
        """Crea una suscripción de MP con cobro recurrente automático.

        Args:
            tenant_id: El tenant que solicita la suscripción.
            plan_type: El tipo de plan destino.
            card_token_id: Token de tarjeta proveniente de CardForm de MercadoPago.js.
            payer_email: Email del pagador.

        Returns:
            La entidad SubscriptionEntity actualizada, con gateway_subscription_id definido.

        Raises:
            PlanNotChangeableError: Si el plan es FREE, no tiene precio o no existe.
            NotFoundError: Si no existe una suscripción para el tenant.
            DuplicatedError: Si el tenant ya tiene una suscripción activa
                gestionada por MP.
        """
        async with self.uow as uow:
            plan_repo = uow.get_repository(IPlanRepository)
            subscription_repo = uow.get_repository(ISubscriptionRepository)

            # Carga el plan
            plan = await plan_repo.get_by_plan_type(plan_type)
            if plan is None:
                raise PlanNotChangeableError(f"No existe el plan: {plan_type.value}")

            # GUARDIA: los planes FREE o de precio cero no pueden tener suscripciones
            if plan.price_monthly is None or plan.price_monthly.amount <= Decimal("0"):
                raise PlanNotChangeableError("No se puede crear una suscripción para el plan FREE")

            # Carga la suscripción
            subscription = await subscription_repo.get_current_by_tenant(tenant_id)
            if subscription is None:
                raise NotFoundError(f"No existe una suscripción para el tenant {tenant_id}")

            # GUARDIA: el tenant ya tiene una suscripción gestionada por la pasarela
            if subscription.gateway_subscription_id is not None:
                raise DuplicatedError(f"El tenant {tenant_id} ya tiene una suscripción activa ({subscription.gateway_subscription_id})")

            # Arma la configuración de auto_recurring
            auto_recurring = AutoRecurringData(
                frequency=1,
                frequency_type="months",
                transaction_amount=float(plan.price_monthly.amount),
                currency_id="ARS",
            )

            external_reference = f"{tenant_id}:{plan_type.value}"
            back_url = self.webhook_url

            # Llama a la pasarela
            result: SubscriptionResult = await self.gateway.create_subscription(
                reason=f"Plan {plan.name} - El Rodeo",
                auto_recurring=auto_recurring,
                payer_email=payer_email,
                card_token_id=card_token_id,
                external_reference=external_reference,
                back_url=back_url,
            )

            # Actualiza la suscripción local con los datos de la pasarela
            now = get_current_datetime()
            updated = replace(
                subscription,
                status=SubscriptionStatus.ACTIVE,
                gateway_subscription_id=result.id,
                gateway_card_id=result.card_id,
                next_billing_date=result.next_billing_date,
                billing_date=result.billing_date,
                current_period_start=now,
                current_period_end=now + timedelta(days=30),
            )
            result_sub = await subscription_repo.update(updated)
            await uow.commit()
            return result_sub
