"""Tests for ISubscriptionRepository — new get_by_gateway_subscription_id method."""

from uuid import UUID

from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.repositories._subscription_repository_port import (
    ISubscriptionRepository,
)


class TestISubscriptionRepositoryGetByGatewayId:
    """Task 1.8: ISubscriptionRepository has get_by_gateway_subscription_id."""

    def test_get_by_gateway_subscription_id_is_abstract(self) -> None:
        """Method should exist and be abstract."""
        assert hasattr(ISubscriptionRepository, "get_by_gateway_subscription_id")
        method = getattr(ISubscriptionRepository, "get_by_gateway_subscription_id")
        assert getattr(method, "__isabstractmethod__", False)

    def test_can_implement_get_by_gateway_subscription_id(self) -> None:
        """A concrete class should implement the method."""

        class ConcreteRepo(ISubscriptionRepository):
            async def create(self, s: SubscriptionEntity) -> SubscriptionEntity:
                raise NotImplementedError

            async def update(self, s: SubscriptionEntity) -> SubscriptionEntity:
                raise NotImplementedError

            async def get_current_by_tenant(self, tid: UUID) -> SubscriptionEntity | None:
                raise NotImplementedError

            async def get_by_id(self, id: UUID) -> SubscriptionEntity | None:
                raise NotImplementedError

            async def list_expired_trials(self) -> list[SubscriptionEntity]:
                raise NotImplementedError

            async def list_expired_active(self) -> list[SubscriptionEntity]:
                raise NotImplementedError

            async def expire_if_still_lapsed(self, subscription_id: UUID, free_plan_id: UUID) -> bool:
                raise NotImplementedError

            async def list_active_near_period_end(self, days: int) -> list[SubscriptionEntity]:
                raise NotImplementedError

            async def get_by_gateway_subscription_id(self, gateway_subscription_id: str) -> SubscriptionEntity | None:
                return None

            async def list_by_tenant(self, tenant_id: UUID, status_filter: SubscriptionStatus | None = None) -> list[SubscriptionEntity]:
                return []

        repo = ConcreteRepo()
        assert isinstance(repo, ISubscriptionRepository)
