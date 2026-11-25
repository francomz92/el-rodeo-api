"""Tests for ReconcileExpiredSubscriptionsBatchCase (T2 — S2/S4).

Mirror of the trial-expiry batch (``tests/unit/billing/infrastructure/workers/
test_billing_tasks.py::TestExpireTrialsBatchCase``): one commit per row, a
failing row is logged and counted without aborting the batch, and a missing
FREE plan turns the run into a no-op. Eligibility is a repository query —
``list_expired_active()`` — never an entity scan.

R4-lost-update: the downgrade is one guarded write
(``expire_if_still_lapsed``); a row renewed after the query is skipped, not overwritten.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.billing.application.uses_cases.subscription_cases.reconcile_expired_subscriptions_batch_case import (
    ReconcileExpiredSubscriptionsBatchCase,
)
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.plans import PlanEntity, QuotaEntity
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.repositories import IPlanRepository, ISubscriptionRepository
from src.billing.domain.value_objects.payment_value_objects import MoneyVO
from src.common.application.ports.uow import IUoW, IUoWFactory


@pytest.fixture
def free_plan() -> PlanEntity:
    return PlanEntity(
        id=uuid4(),
        plan_type=PlanTypeEntity.FREE,
        name="Free",
        description="Gratuito",
        features=[],
        quotas=[QuotaEntity(name="animals", limit=50)],
        price_monthly=MoneyVO(amount=Decimal("0.00")),
    )


def _expired_active_sub(period_end_delta: int = -1) -> SubscriptionEntity:
    """An ACTIVE subscription whose current period already ended."""
    now = datetime.now(tz=timezone.utc)
    return SubscriptionEntity(
        id=uuid4(),
        tenant_id=uuid4(),
        plan_id=uuid4(),
        status=SubscriptionStatus.ACTIVE,
        current_period_start=now - timedelta(days=30),
        current_period_end=now + timedelta(days=period_end_delta),
    )


class _FakeUoW(IUoW):
    """Fake UoW that resolves repositories from a dict and counts commits."""

    def __init__(self, repos: dict) -> None:
        super().__init__()
        self._repos = repos
        self.commit_calls = 0
        self.rollback_calls = 0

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
        self.commit_calls += 1

    async def rollback(self):
        self.rollback_calls += 1

    async def refresh(self, entity):
        pass

    async def dispose(self):
        pass

    def add_before_commit_hook(self, hook):
        pass

    def add_outbox_event(self, event):
        pass


class _FakeUoWFactory(IUoWFactory):
    """Factory returning a pre-configured _FakeUoW."""

    def __init__(self, repos: dict) -> None:
        self.repos = repos
        self.uow = _FakeUoW(repos)

    def __call__(self) -> IUoW:
        return self.uow


def _repos() -> tuple[dict, MagicMock, MagicMock]:
    """Repos dict + (sub_repo, plan_repo) for the reconciliation case."""
    sub_repo = MagicMock()
    plan_repo = MagicMock()
    return {ISubscriptionRepository: sub_repo, IPlanRepository: plan_repo}, sub_repo, plan_repo


class TestReconcileExpiredSubscriptionsBatchCase:
    """ACTIVE past current_period_end → EXPIRED + FREE, one row at a time (S2)."""

    @pytest.mark.asyncio
    async def test_reconciles_one_expired_active_subscription(self, free_plan: PlanEntity) -> None:
        """One row: status and plan change in the same write, then one commit."""
        repos, sub_repo, plan_repo = _repos()
        factory = _FakeUoWFactory(repos)
        plan_repo.get_by_plan_type = AsyncMock(return_value=free_plan)
        expired = _expired_active_sub()
        sub_repo.list_expired_active = AsyncMock(return_value=[expired])
        sub_repo.expire_if_still_lapsed = AsyncMock(return_value=True)

        result = await ReconcileExpiredSubscriptionsBatchCase(uow_factory=factory).execute()

        assert result == {"processed": 1, "succeeded": 1, "failed": 0, "skipped": 0}
        sub_repo.expire_if_still_lapsed.assert_awaited_once_with(expired.id, free_plan.id)
        # The downgrade is one guarded write, never a full-row update (R4).
        sub_repo.update.assert_not_called()
        assert factory.uow.commit_calls == 1
        assert factory.uow.rollback_calls == 0
        # System worker iterates every tenant (S4).
        assert factory.uow.bypass_filter is True

    @pytest.mark.asyncio
    async def test_reconciles_several_expired_active_subscriptions(self, free_plan: PlanEntity) -> None:
        """Several rows: each one is downgraded and committed on its own (S4)."""
        repos, sub_repo, plan_repo = _repos()
        factory = _FakeUoWFactory(repos)
        plan_repo.get_by_plan_type = AsyncMock(return_value=free_plan)
        expired = [_expired_active_sub(-3), _expired_active_sub(-2), _expired_active_sub(-1)]
        sub_repo.list_expired_active = AsyncMock(return_value=expired)
        sub_repo.expire_if_still_lapsed = AsyncMock(return_value=True)

        result = await ReconcileExpiredSubscriptionsBatchCase(uow_factory=factory).execute()

        assert result == {"processed": 3, "succeeded": 3, "failed": 0, "skipped": 0}
        written = [call.args for call in sub_repo.expire_if_still_lapsed.await_args_list]
        assert written == [(sub.id, free_plan.id) for sub in expired]
        sub_repo.update.assert_not_called()
        assert factory.uow.commit_calls == 3
        assert factory.uow.rollback_calls == 0

    @pytest.mark.asyncio
    async def test_no_expired_active_subscriptions_returns_zeroes(self, free_plan: PlanEntity) -> None:
        """No eligible rows: nothing is written."""
        repos, sub_repo, plan_repo = _repos()
        factory = _FakeUoWFactory(repos)
        plan_repo.get_by_plan_type = AsyncMock(return_value=free_plan)
        sub_repo.list_expired_active = AsyncMock(return_value=[])

        result = await ReconcileExpiredSubscriptionsBatchCase(uow_factory=factory).execute()

        assert result == {"processed": 0, "succeeded": 0, "failed": 0, "skipped": 0}
        sub_repo.list_expired_active.assert_awaited_once()
        sub_repo.expire_if_still_lapsed.assert_not_called()
        sub_repo.update.assert_not_called()
        assert factory.uow.commit_calls == 0

    @pytest.mark.asyncio
    async def test_missing_free_plan_skips_the_batch(self) -> None:
        """Without a FREE plan there is nowhere to downgrade — no-op (S4)."""
        repos, sub_repo, plan_repo = _repos()
        factory = _FakeUoWFactory(repos)
        plan_repo.get_by_plan_type = AsyncMock(return_value=None)
        sub_repo.list_expired_active = AsyncMock(return_value=[_expired_active_sub()])

        result = await ReconcileExpiredSubscriptionsBatchCase(uow_factory=factory).execute()

        assert result == {"processed": 0, "succeeded": 0, "failed": 0, "skipped": 0}
        sub_repo.list_expired_active.assert_not_called()
        sub_repo.expire_if_still_lapsed.assert_not_called()
        sub_repo.update.assert_not_called()

    @pytest.mark.asyncio
    async def test_one_failing_row_does_not_abort_the_batch(self, free_plan: PlanEntity) -> None:
        """A failing row is rolled back and counted; the next row still runs (S4)."""
        repos, sub_repo, plan_repo = _repos()
        factory = _FakeUoWFactory(repos)
        plan_repo.get_by_plan_type = AsyncMock(return_value=free_plan)
        first = _expired_active_sub(-2)
        second = _expired_active_sub(-1)
        sub_repo.list_expired_active = AsyncMock(return_value=[first, second])

        async def _expire(sub_id, free_plan_id: object) -> bool:
            if sub_id == first.id:
                raise ValueError("DB error")
            return True

        sub_repo.expire_if_still_lapsed = AsyncMock(side_effect=_expire)

        result = await ReconcileExpiredSubscriptionsBatchCase(uow_factory=factory).execute()

        assert result == {"processed": 2, "succeeded": 1, "failed": 1, "skipped": 0}
        assert factory.uow.rollback_calls == 1
        assert factory.uow.commit_calls == 1

    @pytest.mark.asyncio
    async def test_renewed_subscription_is_not_downgraded(self, free_plan: PlanEntity) -> None:
        """R4-lost-update: a renewal after the query must survive the batch (no commit, no full-row update)."""
        repos, sub_repo, plan_repo = _repos()
        factory = _FakeUoWFactory(repos)
        plan_repo.get_by_plan_type = AsyncMock(return_value=free_plan)
        stale = _expired_active_sub()
        sub_repo.list_expired_active = AsyncMock(return_value=[stale])
        sub_repo.expire_if_still_lapsed = AsyncMock(return_value=False)

        result = await ReconcileExpiredSubscriptionsBatchCase(uow_factory=factory).execute()

        assert result == {"processed": 1, "succeeded": 0, "failed": 0, "skipped": 1}
        sub_repo.expire_if_still_lapsed.assert_awaited_once_with(stale.id, free_plan.id)
        sub_repo.update.assert_not_called()
        assert factory.uow.commit_calls == 0
        assert factory.uow.rollback_calls == 0

    @pytest.mark.asyncio
    async def test_skipped_rows_are_counted_separately(self, free_plan: PlanEntity) -> None:
        """A row that no longer matches is skipped, not failed, and the batch goes on."""
        repos, sub_repo, plan_repo = _repos()
        factory = _FakeUoWFactory(repos)
        plan_repo.get_by_plan_type = AsyncMock(return_value=free_plan)
        renewed = _expired_active_sub(-2)
        lapsed = [_expired_active_sub(-3), renewed, _expired_active_sub(-1)]
        sub_repo.list_expired_active = AsyncMock(return_value=lapsed)
        sub_repo.expire_if_still_lapsed = AsyncMock(side_effect=lambda sub_id, _free: sub_id != renewed.id)

        result = await ReconcileExpiredSubscriptionsBatchCase(uow_factory=factory).execute()

        assert result == {"processed": 3, "succeeded": 2, "failed": 0, "skipped": 1}
        assert factory.uow.commit_calls == 2
        assert factory.uow.rollback_calls == 0
