"""Tests for ISubscriptionRepository port interface."""

from abc import ABC
from uuid import UUID

import pytest

from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.repositories._subscription_repository_port import (
    ISubscriptionRepository,
)


class TestISubscriptionRepository:
    """Task 1.9: ISubscriptionRepository port interface.

    Tests that the port can be implemented (ABC enforcement).
    """

    def test_is_abstract(self) -> None:
        """ISubscriptionRepository should not be instantiable directly."""
        with pytest.raises(TypeError):
            ISubscriptionRepository()  # type: ignore[abstract]

    def test_expire_if_still_lapsed_is_abstract(self) -> None:
        """R4-lost-update: the guarded downgrade is part of the port contract."""
        assert getattr(ISubscriptionRepository.expire_if_still_lapsed, "__isabstractmethod__", False)

    def test_can_be_implemented(self) -> None:
        """A concrete class should be able to implement ISubscriptionRepository."""

        class ConcreteSubscriptionRepository(ISubscriptionRepository):
            async def create(self, subscription: SubscriptionEntity) -> SubscriptionEntity:
                raise NotImplementedError

            async def update(self, subscription: SubscriptionEntity) -> SubscriptionEntity:
                raise NotImplementedError

            async def get_current_by_tenant(self, tenant_id: UUID) -> SubscriptionEntity | None:
                raise NotImplementedError

            async def get_by_id(self, id: UUID) -> SubscriptionEntity | None:
                raise NotImplementedError

            async def list_expired_trials(self) -> list[SubscriptionEntity]:
                raise NotImplementedError

            async def list_expired_active(self) -> list[SubscriptionEntity]:
                raise NotImplementedError

            async def expire_if_still_lapsed(self, subscription_id: UUID, free_plan_id: UUID) -> bool:
                raise NotImplementedError

            async def list_active_near_period_end(self, days_ahead: int) -> list[SubscriptionEntity]:
                raise NotImplementedError

            async def get_by_gateway_subscription_id(self, gateway_subscription_id: str) -> SubscriptionEntity | None:
                return None

            async def list_by_tenant(self, tenant_id: UUID, status_filter: str | None = None) -> list[SubscriptionEntity]:
                return []

        repo = ConcreteSubscriptionRepository()
        assert isinstance(repo, ISubscriptionRepository)
        assert isinstance(repo, ABC)
