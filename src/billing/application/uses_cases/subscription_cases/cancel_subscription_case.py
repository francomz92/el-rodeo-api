"""CancelSubscriptionCase — cancela una suscripción de MP."""

from dataclasses import replace
from uuid import UUID

from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.repositories import (
    IPaymentGateway,
    ISubscriptionRepository,
)
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import NotFoundError
from src.common.utils.date_utils import get_current_datetime


class CancelSubscriptionCase:
    """Use case que cancela una suscripción de MP.

    Busca la suscripción, valida que pertenezca al tenant y:
    - Si ya está CANCELED: no hace nada (idempotente)
    - En caso contrario: llama a gateway.cancel_subscription() y actualiza el estado local
    """

    def __init__(
        self,
        uow: IUoW,
        gateway: IPaymentGateway,
    ) -> None:
        self.uow = uow
        self.gateway = gateway

    async def execute(
        self,
        subscription_id: UUID,
        tenant_id: UUID,
    ) -> SubscriptionEntity:
        """Cancela una suscripción de MP.

        Args:
            subscription_id: El UUID local de la suscripción.
            tenant_id: El tenant que solicita la cancelación.

        Returns:
            La entidad SubscriptionEntity actualizada con status=CANCELED.

        Raises:
            NotFoundError: Si la suscripción no existe o pertenece a otro
                tenant.
        """
        async with self.uow as uow:
            subscription_repo = uow.get_repository(ISubscriptionRepository)

            subscription = await subscription_repo.get_by_id(subscription_id)
            if subscription is None or subscription.tenant_id != tenant_id:
                raise NotFoundError(f"No existe la suscripción {subscription_id}")

            # Idempotente: ya está cancelada
            if subscription.status == SubscriptionStatus.CANCELED:
                return subscription

            # Cancela en la pasarela
            if subscription.gateway_subscription_id:
                await self.gateway.cancel_subscription(subscription.gateway_subscription_id)

            # Actualiza el estado local
            now = get_current_datetime()
            updated = replace(
                subscription,
                status=SubscriptionStatus.CANCELED,
                canceled_at=now,
            )
            result = await subscription_repo.update(updated)
            await uow.commit()
            return result
