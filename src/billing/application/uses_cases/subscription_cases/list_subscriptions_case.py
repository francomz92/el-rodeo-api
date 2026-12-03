"""ListSubscriptionsCase — lista las suscripciones de un tenant."""

from uuid import UUID

from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.repositories import ISubscriptionRepository
from src.common.application.ports.uow import IUoW


class ListSubscriptionsCase:
    """Use case para listar las suscripciones de un tenant.

    Todas las consultas están acotadas al tenant solicitante para hacer cumplir
    el aislamiento entre tenants.
    """

    def __init__(self, uow: IUoW) -> None:
        self.uow = uow

    async def execute(
        self,
        tenant_id: UUID,
        status_filter: SubscriptionStatus | None = None,
    ) -> list[SubscriptionEntity]:
        """Devuelve las suscripciones de un tenant, opcionalmente filtradas por estado."""
        async with self.uow as uow:
            sub_repo = uow.get_repository(ISubscriptionRepository)
            return await sub_repo.list_by_tenant(tenant_id, status_filter=status_filter)
