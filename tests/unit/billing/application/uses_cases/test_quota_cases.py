"""Tests for CheckQuotaCase.

Replaces the old ``QuotaEnforcementService`` tests: that service was deleted
in the billing refactor (odd/tasks/billing-refactor.md U3) and the quota rules
now live in ``application/uses_cases/quota_cases/check_quota_case.py``.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.billing.application.uses_cases.quota_cases.check_quota_case import (
    CheckQuotaCase,
)
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.plans import FeatureEntity, PlanEntity, QuotaEntity
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.exceptions import QuotaExceededException
from src.billing.domain.repositories import IPlanRepository, ISubscriptionRepository
from src.common.application.ports.uow import IUoW


class _FakeUoW(IUoW):
    """Fake UoW that resolves repositories from a dict and tracks commit."""

    def __init__(self, repos: dict) -> None:
        super().__init__()
        self._repos = repos
        self.committed = False
        self.rolled_back = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def get_repository(self, repository_type):
        repo = self._repos.get(repository_type)
        if repo is None:
            raise ValueError(f"No mock repo for {repository_type}")
        return repo

    async def commit(self):
        self.committed = True

    async def rollback(self):
        self.rolled_back = True

    async def refresh(self, entity):
        pass

    async def dispose(self):
        pass

    def add_before_commit_hook(self, hook):
        pass

    def add_outbox_event(self, event):
        pass


class TestCheckQuotaCase:
    """CheckQuotaCase enforces plan quotas against subscription metadata."""

    def setup_method(self) -> None:
        """Set up the case with mocked repositories behind a fake UoW."""
        self.plan_repo = MagicMock()
        self.subscription_repo = MagicMock()
        self.uow = _FakeUoW(
            {
                IPlanRepository: self.plan_repo,
                ISubscriptionRepository: self.subscription_repo,
            }
        )
        self.case = CheckQuotaCase(uow=self.uow)

        self.tenant_id = uuid4()
        self.plan_with_quotas = PlanEntity(
            id=uuid4(),
            plan_type=PlanTypeEntity.PRO,
            name="Pro",
            description="Pro plan with quotas",
            features=[FeatureEntity(name="api_access")],
            quotas=[
                QuotaEntity(name="animals", limit=500, description="Max animals"),
                QuotaEntity(name="users", limit=25, description="Max users"),
                QuotaEntity(name="storage", limit=-1, description="Unlimited storage"),
            ],
        )
        self.active_subscription = SubscriptionEntity(
            id=uuid4(),
            tenant_id=self.tenant_id,
            plan_id=self.plan_with_quotas.id,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=datetime.now(timezone.utc),
            current_period_end=datetime.now(timezone.utc) + timedelta(days=30),
            metadata={"animals": 10, "users": 3, "storage": 100},
        )

    @pytest.mark.asyncio
    async def test_check_quota_passes_when_under_limit(self) -> None:
        """Should return None when current usage + delta is within limit."""
        self.subscription_repo.get_current_by_tenant = AsyncMock(return_value=self.active_subscription)
        self.plan_repo.get_by_id = AsyncMock(return_value=self.plan_with_quotas)

        result = await self.case.execute(
            tenant_id=self.tenant_id,
            resource="animals",
            delta=1,
        )

        assert result is None

    @pytest.mark.asyncio
    async def test_check_quota_raises_when_over_limit(self) -> None:
        """Should raise QuotaExceededException when delta exceeds limit."""
        sub_at_limit = SubscriptionEntity(
            id=self.active_subscription.id,
            tenant_id=self.tenant_id,
            plan_id=self.plan_with_quotas.id,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=self.active_subscription.current_period_start,
            current_period_end=self.active_subscription.current_period_end,
            metadata={"animals": 500, "users": 3},  # animals already at limit
        )
        self.subscription_repo.get_current_by_tenant = AsyncMock(return_value=sub_at_limit)
        self.plan_repo.get_by_id = AsyncMock(return_value=self.plan_with_quotas)

        with pytest.raises(QuotaExceededException) as exc_info:
            await self.case.execute(
                tenant_id=self.tenant_id,
                resource="animals",
                delta=1,
            )

        assert exc_info.value.resource_name == "animals"
        assert exc_info.value.limit == 500
        assert exc_info.value.current_usage == 500

    @pytest.mark.asyncio
    async def test_skip_check_bypasses_enforcement(self) -> None:
        """Should return None immediately when skip_check=True, no repos called."""
        # get_current_by_tenant should NOT be called when skip_check is True
        self.subscription_repo.get_current_by_tenant = AsyncMock()

        result = await self.case.execute(
            tenant_id=self.tenant_id,
            resource="animals",
            delta=999999,
            skip_check=True,
        )

        assert result is None
        self.subscription_repo.get_current_by_tenant.assert_not_called()

    @pytest.mark.asyncio
    async def test_unlimited_quota_never_raises(self) -> None:
        """Should pass when quota limit is -1 (unlimited) regardless of usage."""
        self.subscription_repo.get_current_by_tenant = AsyncMock(return_value=self.active_subscription)
        self.plan_repo.get_by_id = AsyncMock(return_value=self.plan_with_quotas)

        result = await self.case.execute(
            tenant_id=self.tenant_id,
            resource="storage",
            delta=999999,
        )

        assert result is None

    @pytest.mark.asyncio
    async def test_resource_without_quota_allows_usage(self) -> None:
        """A resource the plan does not define is not limited."""
        self.subscription_repo.get_current_by_tenant = AsyncMock(return_value=self.active_subscription)
        self.plan_repo.get_by_id = AsyncMock(return_value=self.plan_with_quotas)

        result = await self.case.execute(
            tenant_id=self.tenant_id,
            resource="vet_visits",
            delta=999999,
        )

        assert result is None

    @pytest.mark.asyncio
    async def test_missing_subscription_raises(self) -> None:
        """No subscription for the tenant fails loudly."""
        self.subscription_repo.get_current_by_tenant = AsyncMock(return_value=None)

        with pytest.raises(ValueError, match="No existe una suscripción"):
            await self.case.execute(
                tenant_id=self.tenant_id,
                resource="animals",
                delta=1,
            )
