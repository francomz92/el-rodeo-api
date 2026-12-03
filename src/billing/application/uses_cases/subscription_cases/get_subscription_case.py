"""GetSubscriptionCase — obtiene una suscripción con aislamiento por tenant."""

from uuid import UUID

from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.repositories import ISubscriptionRepository
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import NotFoundError


class GetSubscriptionCase:
    """Use case para obtener una única suscripción del tenant solicitante."""

    def __init__(self, uow: IUoW) -> None:
        self.uow = uow

    async def execute(
        self,
        subscription_id: UUID,
        tenant_id: UUID,
    ) -> SubscriptionEntity:
        """Devuelve la suscripción o lanza NotFoundError (aislada por tenant)."""
        async with self.uow as uow:
            sub_repo = uow.get_repository(ISubscriptionRepository)
            subscription = await sub_repo.get_by_id(subscription_id)
            if subscription is None or subscription.tenant_id != tenant_id:
                raise NotFoundError("No existe la suscripción")
            return subscription
