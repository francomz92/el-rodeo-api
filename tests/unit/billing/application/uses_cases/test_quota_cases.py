"""Tests for CheckQuotaCase.

Replaces the old ``QuotaEnforcementService`` tests: that service was deleted
in the billing refactor (odd/tasks/billing-refactor.md U3) and the quota rules
now live in ``application/uses_cases/quota_cases/check_quota_case.py``.

Since odd/tasks/pro-feature-gate.md the decision itself lives in the pure
``domain/services/quota_policy.py`` (S7) and current usage comes from the
resource's owning table through a usage-counter port (S5), never from
``subscription.metadata``.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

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


class _FakeUsageCounter:
    """Counter double: reports a fixed usage and records who was asked."""

    def __init__(self, resource: str, usage: int) -> None:
        self.resource = resource
        self.usage = usage
        self.calls: list[UUID] = []

    async def count_for_tenant(self, tenant_id: UUID) -> int:
        self.calls.append(tenant_id)
        return self.usage


class _FakeUoW(IUoW):
    """Fake UoW that resolves repositories from a dict and tracks lifecycle."""

    def __init__(self, repos: dict) -> None:
        super().__init__()
        self._repos = repos
        self.committed = False
        self.rolled_back = False
        self.disposed = False
        self.entered = 0
        self.exited = 0

    async def __aenter__(self):
        self.entered += 1
        return self

    async def __aexit__(self, *args):
        self.exited += 1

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
        self.disposed = True

    def add_before_commit_hook(self, hook):
        pass

    def add_outbox_event(self, event):
        pass


class TestCheckQuotaCase:
    """CheckQuotaCase enforces plan quotas against the owning table usage."""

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
        self.animals = _FakeUsageCounter("animals", usage=10)
        self.users = _FakeUsageCounter("users", usage=3)
        self.storage = _FakeUsageCounter("storage", usage=100)
        self.counters = {
            counter.resource: counter for counter in (self.animals, self.users, self.storage)
        }
        self.case = CheckQuotaCase(
            uow=self.uow,
            usage_counter_resolver=self.counters.get,
        )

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
        assert self.animals.calls == [self.tenant_id]

    @pytest.mark.asyncio
    async def test_check_quota_raises_when_over_limit(self) -> None:
        """Should raise QuotaExceededException when delta exceeds limit."""
        self.animals.usage = 500  # animals already at limit
        sub_at_limit = SubscriptionEntity(
            id=self.active_subscription.id,
            tenant_id=self.tenant_id,
            plan_id=self.plan_with_quotas.id,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=self.active_subscription.current_period_start,
            current_period_end=self.active_subscription.current_period_end,
            metadata={"animals": 500, "users": 3},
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
        # S7: the failing path must not dispose the request-scoped UoW either.
        assert self.uow.disposed is False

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
        assert self.animals.calls == []

    @pytest.mark.asyncio
    async def test_unlimited_quota_never_raises(self) -> None:
        """Should pass when quota limit is -1 (unlimited) regardless of usage."""
        self.storage.usage = 10_000_000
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

    @pytest.mark.asyncio
    async def test_missing_plan_raises(self) -> None:
        """A subscription pointing at an absent plan fails loudly."""
        self.subscription_repo.get_current_by_tenant = AsyncMock(return_value=self.active_subscription)
        self.plan_repo.get_by_id = AsyncMock(return_value=None)

        with pytest.raises(ValueError, match="No existe el plan"):
            await self.case.execute(
                tenant_id=self.tenant_id,
                resource="animals",
                delta=1,
            )


class TestUsageSourceOwningTable:
    """S5: current usage is counted on the owning table, not in metadata."""

    def _case(self, uow: _FakeUoW, counter: _FakeUsageCounter) -> CheckQuotaCase:
        return CheckQuotaCase(
            uow=uow,
            usage_counter_resolver={counter.resource: counter}.get,
        )

    @pytest.mark.asyncio
    async def test_counter_usage_wins_over_misleading_metadata(self) -> None:
        """Metadata says there is room, the owning table says the quota is full."""
        tenant_id = uuid4()
        plan = PlanEntity(
            id=uuid4(),
            plan_type=PlanTypeEntity.FREE,
            name="Free",
            description="Free plan",
            features=[],
            quotas=[QuotaEntity(name="animals", limit=50)],
        )
        subscription = SubscriptionEntity(
            id=uuid4(),
            tenant_id=tenant_id,
            plan_id=plan.id,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=datetime.now(timezone.utc),
            current_period_end=datetime.now(timezone.utc) + timedelta(days=30),
            metadata={"animals": 1},  # misleading: only one animal "used"
        )
        subscription_repo = MagicMock()
        subscription_repo.get_current_by_tenant = AsyncMock(return_value=subscription)
        plan_repo = MagicMock()
        plan_repo.get_by_id = AsyncMock(return_value=plan)
        uow = _FakeUoW({IPlanRepository: plan_repo, ISubscriptionRepository: subscription_repo})
        counter = _FakeUsageCounter("animals", usage=50)
        case = self._case(uow, counter)

        with pytest.raises(QuotaExceededException) as exc_info:
            await case.execute(tenant_id=tenant_id, resource="animals", delta=1)

        assert exc_info.value.current_usage == 50
        assert exc_info.value.limit == 50
        assert counter.calls == [tenant_id]

    @pytest.mark.asyncio
    async def test_metadata_does_not_override_a_low_real_usage(self) -> None:
        """Metadata says the quota is exhausted, the owning table says otherwise."""
        tenant_id = uuid4()
        plan = PlanEntity(
            id=uuid4(),
            plan_type=PlanTypeEntity.FREE,
            name="Free",
            description="Free plan",
            features=[],
            quotas=[QuotaEntity(name="animals", limit=50)],
        )
        subscription = SubscriptionEntity(
            id=uuid4(),
            tenant_id=tenant_id,
            plan_id=plan.id,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=datetime.now(timezone.utc),
            current_period_end=datetime.now(timezone.utc) + timedelta(days=30),
            metadata={"animals": 999_999},  # misleading: metadata would deny
        )
        subscription_repo = MagicMock()
        subscription_repo.get_current_by_tenant = AsyncMock(return_value=subscription)
        plan_repo = MagicMock()
        plan_repo.get_by_id = AsyncMock(return_value=plan)
        uow = _FakeUoW({IPlanRepository: plan_repo, ISubscriptionRepository: subscription_repo})
        counter = _FakeUsageCounter("animals", usage=10)
        case = self._case(uow, counter)

        result = await case.execute(tenant_id=tenant_id, resource="animals", delta=1)

        assert result is None

    @pytest.mark.asyncio
    async def test_unknown_resource_counts_as_zero_usage(self) -> None:
        """No counter for the resource: usage is unknown and treated as 0."""
        tenant_id = uuid4()
        plan = PlanEntity(
            id=uuid4(),
            plan_type=PlanTypeEntity.FREE,
            name="Free",
            description="Free plan",
            features=[],
            quotas=[QuotaEntity(name="storage", limit=5)],
        )
        subscription = SubscriptionEntity(
            id=uuid4(),
            tenant_id=tenant_id,
            plan_id=plan.id,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=datetime.now(timezone.utc),
            current_period_end=datetime.now(timezone.utc) + timedelta(days=30),
            metadata={"storage": 5},  # ignored: not a counter-backed resource
        )
        subscription_repo = MagicMock()
        subscription_repo.get_current_by_tenant = AsyncMock(return_value=subscription)
        plan_repo = MagicMock()
        plan_repo.get_by_id = AsyncMock(return_value=plan)
        uow = _FakeUoW({IPlanRepository: plan_repo, ISubscriptionRepository: subscription_repo})
        case = CheckQuotaCase(uow=uow, usage_counter_resolver={}.get)

        assert await case.execute(tenant_id=tenant_id, resource="storage", delta=5) is None


class TestSharedUoWIsNotOwned:
    """S7: the case must never enter/exit or dispose the request-scoped UoW."""

    @pytest.mark.asyncio
    async def test_execute_does_not_enter_or_dispose_the_shared_uow(self) -> None:
        tenant_id = uuid4()
        plan = PlanEntity(
            id=uuid4(),
            plan_type=PlanTypeEntity.FREE,
            name="Free",
            description="Free plan",
            features=[],
            quotas=[QuotaEntity(name="animals", limit=50)],
        )
        subscription = SubscriptionEntity(
            id=uuid4(),
            tenant_id=tenant_id,
            plan_id=plan.id,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=datetime.now(timezone.utc),
            current_period_end=datetime.now(timezone.utc) + timedelta(days=30),
        )
        subscription_repo = MagicMock()
        subscription_repo.get_current_by_tenant = AsyncMock(return_value=subscription)
        plan_repo = MagicMock()
        plan_repo.get_by_id = AsyncMock(return_value=plan)
        uow = _FakeUoW({IPlanRepository: plan_repo, ISubscriptionRepository: subscription_repo})
        case = CheckQuotaCase(
            uow=uow,
            usage_counter_resolver={"animals": _FakeUsageCounter("animals", usage=1)}.get,
        )

        assert await case.execute(tenant_id=tenant_id, resource="animals", delta=1) is None

        assert uow.entered == 0
        assert uow.exited == 0
        assert uow.disposed is False
        assert uow.committed is False
        assert uow.rolled_back is False
