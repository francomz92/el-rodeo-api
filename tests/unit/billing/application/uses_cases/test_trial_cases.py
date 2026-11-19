"""Tests for the trial use cases (start / cancel / expire).

Replaces the old ``TrialManagementService`` tests: that service was deleted
in the billing refactor (odd/tasks/billing-refactor.md U3) and its behaviour
now lives in ``application/uses_cases/trial_cases/*_case.py``. The domain
rules it used to hold are in
``domain/services/subscription_services/trial_service.py``.

F2-5 map #18 (odd/tasks/billing-refactor.md L10/L11): the ``CancelTrialCase``
and ``ExpireTrialCase`` tests were removed together with those cases — both
were unreachable (``CancelTrialCase`` duplicated ``CancelSubscriptionCase``
and ``ExpireTrialCase`` was superseded by the worker's
``ExpireTrialsBatchCase``).
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.billing.application.uses_cases.trial_cases.start_trial_case import (
    StartTrialCase,
)
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.plans import PlanEntity, QuotaEntity
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.repositories import IPlanRepository, ISubscriptionRepository
from src.billing.domain.services.subscription_services.trial_service import TrialService
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import DuplicatedError
from src.common.infrastructure.core._config import settings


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


class _TrialCasesBase:
    """Shared setup: mocked plan/subscription repos behind a fake UoW."""

    def setup_method(self) -> None:
        self.plan_repo = MagicMock()
        self.subscription_repo = MagicMock()
        # A.15: StartTrialCase checks for an existing subscription first;
        # default to "none exists" so the success-path tests exercise create().
        self.subscription_repo.get_current_by_tenant = AsyncMock(return_value=None)
        self.uow = _FakeUoW(
            {
                IPlanRepository: self.plan_repo,
                ISubscriptionRepository: self.subscription_repo,
            }
        )

        self.tenant_id = uuid4()
        now = datetime.now(timezone.utc)

        self.pro_plan = PlanEntity(
            id=uuid4(),
            plan_type=PlanTypeEntity.PRO,
            name="Pro",
            description="Plan profesional",
            features=[],
            quotas=[QuotaEntity(name="animals", limit=500)],
        )
        self.free_plan = PlanEntity(
            id=uuid4(),
            plan_type=PlanTypeEntity.FREE,
            name="Free",
            description="Plan gratuito",
            features=[],
            quotas=[QuotaEntity(name="animals", limit=50)],
        )

        self.trial_subscription = SubscriptionEntity(
            id=uuid4(),
            tenant_id=self.tenant_id,
            plan_id=self.pro_plan.id,
            status=SubscriptionStatus.TRIAL,
            current_period_start=now - timedelta(days=5),
            current_period_end=now + timedelta(days=9),
            trial_end=now + timedelta(days=9),
        )

    @property
    def start_case(self) -> StartTrialCase:
        # Production wires TrialService with settings.TRIAL_DAYS
        # (src/auth/infrastructure/composition.py).
        return StartTrialCase(uow=self.uow, service=TrialService(trial_days=settings.TRIAL_DAYS))


class TestStartTrialCase(_TrialCasesBase):
    """StartTrialCase creates a configured-duration trial subscription."""

    @pytest.mark.asyncio
    async def test_start_trial_creates_subscription_with_trial_status_and_pro_plan(
        self,
    ) -> None:
        """3.1 start_trial creates TRIAL subscription linked to PRO plan and tenant."""
        self.plan_repo.get_by_plan_type = AsyncMock(return_value=self.pro_plan)
        self.subscription_repo.create = AsyncMock(side_effect=lambda sub: sub)

        result = await self.start_case.execute(self.tenant_id)

        assert result.status == SubscriptionStatus.TRIAL
        assert result.plan_id == self.pro_plan.id
        assert result.tenant_id == self.tenant_id
        assert result.trial_end is not None
        self.plan_repo.get_by_plan_type.assert_awaited_once_with(PlanTypeEntity.PRO)

    @pytest.mark.asyncio
    async def test_start_trial_rejects_duplicate_tenant_subscription(self) -> None:
        """A.15 (L15): a tenant with an existing subscription cannot start another trial."""
        self.subscription_repo.get_current_by_tenant = AsyncMock(
            return_value=self.trial_subscription
        )

        with pytest.raises(DuplicatedError, match="ya tiene una suscripción"):
            await self.start_case.execute(self.tenant_id)

        self.subscription_repo.create.assert_not_called()

    @pytest.mark.asyncio
    async def test_start_trial_uses_correct_trial_duration(self) -> None:
        """3.1 Trial duration should match settings.TRIAL_DAYS (default 14)."""
        self.plan_repo.get_by_plan_type = AsyncMock(return_value=self.pro_plan)
        self.subscription_repo.create = AsyncMock(side_effect=lambda sub: sub)

        result = await self.start_case.execute(self.tenant_id)

        assert result.trial_end is not None
        expected_duration = timedelta(days=settings.TRIAL_DAYS)
        actual_duration = result.trial_end - result.current_period_start
        # Allow slight time diff due to execution time (< 2 seconds)
        assert abs((actual_duration - expected_duration).total_seconds()) < 2

    @pytest.mark.asyncio
    async def test_start_trial_can_target_explicit_plan_type(self) -> None:
        """plan_type is an argument (the provisioner passes FREE)."""
        self.plan_repo.get_by_plan_type = AsyncMock(return_value=self.free_plan)
        self.subscription_repo.create = AsyncMock(side_effect=lambda sub: sub)

        result = await self.start_case.execute(self.tenant_id, plan_type=PlanTypeEntity.FREE)

        assert result.plan_id == self.free_plan.id
        self.plan_repo.get_by_plan_type.assert_awaited_once_with(PlanTypeEntity.FREE)
