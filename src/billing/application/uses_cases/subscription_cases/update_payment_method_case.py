"""UpdatePaymentMethodCase — actualiza la tarjeta de una suscripción de MP."""

from dataclasses import replace
from uuid import UUID

from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.repositories import (
    IPaymentGateway,
    ISubscriptionRepository,
)
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import BusinessValidationError, NotFoundError


class UpdatePaymentMethodCase:
    """Use case que actualiza el método de pago (tarjeta) de una suscripción de MP."""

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
        card_token_id: str,
    ) -> SubscriptionEntity:
        """Actualiza el método de pago (tarjeta) de una suscripción de MP.

        Args:
            subscription_id: El UUID local de la suscripción.
            tenant_id: El tenant que solicita la actualización.
            card_token_id: El token de la tarjeta nueva, proveniente de CardForm de MercadoPago.js.

        Returns:
            La entidad SubscriptionEntity actualizada con el nuevo gateway_card_id.

        Raises:
            NotFoundError: Si la suscripción no existe o pertenece a otro
                tenant.
        """
        async with self.uow as uow:
            subscription_repo = uow.get_repository(ISubscriptionRepository)

            subscription = await subscription_repo.get_by_id(subscription_id)
            if subscription is None or subscription.tenant_id != tenant_id:
                raise NotFoundError(f"No existe la suscripción {subscription_id}")

            # Actualiza en la pasarela
            if not subscription.gateway_subscription_id:
                raise BusinessValidationError(
                    "La suscripción no está gestionada por la pasarela de pago; no se puede actualizar su método de pago",
                )
            result = await self.gateway.update_subscription(
                subscription.gateway_subscription_id,
                {"card_token_id": card_token_id},
            )
            new_card_id = result.card_id

            # Actualiza el estado local
            updated = replace(
                subscription,
                gateway_card_id=new_card_id,
            )
            result_sub = await subscription_repo.update(updated)
            await uow.commit()
            return result_sub
