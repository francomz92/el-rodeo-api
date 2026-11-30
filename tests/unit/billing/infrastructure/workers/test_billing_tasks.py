"""Tests for Celery billing tasks (PR 5 tasks 5.3 & 5.4) and their cases.

The tasks are thin wrappers now: all orchestration lives in
``ExpireTrialsBatchCase`` and ``MonthlyBillingCase``, so the task tests patch
those CASE classes and assert the wrapper contract (summary dict out, MP client
init failure short-circuits, and an unexpected case error propagates so Celery
records a FAILURE instead of a healthy empty run). The
per-subscription batch semantics (one failing subscription must not crash the
batch) are tested one level down, directly on the cases.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.billing.application.uses_cases.subscription_cases.monthly_billing_case import (
    MonthlyBillingCase,
)
from src.billing.application.uses_cases.trial_cases.expire_trials_batch_case import (
    ExpireTrialsBatchCase,
)
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.plans import PlanEntity, QuotaEntity
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.exceptions import PaymentGatewayError
from src.billing.domain.repositories import (
    IPaymentRepository,
    IPlanRepository,
    ISubscriptionRepository,
    PreferenceResult,
)
from src.billing.domain.value_objects.payment_value_objects import MoneyVO
from src.common.application.ports.uow import IUoW, IUoWFactory

# ── Fixtures ─────────────────────────────────────────────────────────────────


def now() -> datetime:
    return datetime.now(timezone.utc)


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


@pytest.fixture
def pro_plan() -> PlanEntity:
    return PlanEntity(
        id=uuid4(),
        plan_type=PlanTypeEntity.PRO,
        name="Pro",
        description="Plan profesional",
        features=[],
        quotas=[QuotaEntity(name="animals", limit=500)],
        price_monthly=MoneyVO(amount=Decimal("15.00")),
    )


def _make_sub(
    *,
    status: SubscriptionStatus = SubscriptionStatus.TRIAL,
    trial_end_delta: int = -1,
    period_end_delta: int | None = None,
    gateway_subscription_id: str | None = None,
) -> SubscriptionEntity:
    """Helper to construct a SubscriptionEntity with sensible defaults."""
    return SubscriptionEntity(
        id=uuid4(),
        tenant_id=uuid4(),
        plan_id=uuid4(),
        status=status,
        current_period_start=now() - timedelta(days=30),
        current_period_end=(now() + timedelta(days=period_end_delta) if period_end_delta is not None else None),
        trial_end=(now() + timedelta(days=trial_end_delta) if trial_end_delta is not None else None),
        gateway_subscription_id=gateway_subscription_id,
    )


class _FakeUoW(IUoW):
    """Fake UoW that resolves repositories from a dict and tracks commit/rollback."""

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


class _FakeUoWFactory(IUoWFactory):
    """Factory returning a pre-configured _FakeUoW."""

    def __init__(self, repos: dict) -> None:
        self.repos = repos
        self.uow = _FakeUoW(repos)

    def __call__(self) -> IUoW:
        return self.uow


def _batch_repos() -> tuple[dict, MagicMock, MagicMock, MagicMock]:
    """Repos dict + (sub_repo, plan_repo, payment_repo) for the batch cases."""
    sub_repo = MagicMock()
    plan_repo = MagicMock()
    payment_repo = MagicMock()
    repos = {
        ISubscriptionRepository: sub_repo,
        IPlanRepository: plan_repo,
        IPaymentRepository: payment_repo,
    }
    return repos, sub_repo, plan_repo, payment_repo


# ═══════════════════════════════════════════════════════════════════════════════
# 5.3  expire_trials_task
# ═══════════════════════════════════════════════════════════════════════════════


class TestExpireTrialsTask:
    """Task 5.3 — the Celery wrapper around ExpireTrialsBatchCase."""

    EXPIRE_MODULE = "src.billing.infrastructure.workers._expire_trials_task"

    @patch("{}.ExpireTrialsBatchCase".format(EXPIRE_MODULE))
    def test_task_returns_case_summary(self, mock_case_cls: MagicMock) -> None:
        """The task returns exactly what the case returns."""
        from src.billing.infrastructure.workers._expire_trials_task import (
            expire_trials_task,
        )

        summary = {"processed": 3, "succeeded": 2, "failed": 1}
        mock_case_cls.return_value.execute = AsyncMock(return_value=summary)

        result = expire_trials_task()

        assert result == summary
        mock_case_cls.assert_called_once()
        mock_case_cls.return_value.execute.assert_awaited_once()

    @patch("{}.ExpireTrialsBatchCase".format(EXPIRE_MODULE))
    def test_case_failure_propagates(
        self,
        mock_case_cls: MagicMock,
    ) -> None:
        """R1/R3-1: an unexpected case error reaches Celery as a failure."""
        from src.billing.infrastructure.workers._expire_trials_task import (
            expire_trials_task,
        )

        mock_case_cls.return_value.execute = AsyncMock(side_effect=RuntimeError("boom"))

        with pytest.raises(RuntimeError, match="boom"):
            expire_trials_task()


# ═══════════════════════════════════════════════════════════════════════════════
# 5.3  ExpireTrialsBatchCase — batch semantics
# ═══════════════════════════════════════════════════════════════════════════════


class TestExpireTrialsBatchCase:
    """ExpireTrialsBatchCase expires every trial past its end, per subscription."""

    @pytest.mark.asyncio
    async def test_expires_expired_trials(self, free_plan: PlanEntity) -> None:
        """Should transition TRIAL → EXPIRED and assign FREE plan."""
        repos, sub_repo, plan_repo, _payment_repo = _batch_repos()
        factory = _FakeUoWFactory(repos)
        plan_repo.get_by_plan_type = AsyncMock(return_value=free_plan)
        expired = _make_sub(status=SubscriptionStatus.TRIAL, trial_end_delta=-1)
        sub_repo.list_expired_trials = AsyncMock(return_value=[expired])
        sub_repo.update = AsyncMock(side_effect=lambda sub: sub)

        result = await ExpireTrialsBatchCase(uow_factory=factory).execute()

        assert result == {"processed": 1, "succeeded": 1, "failed": 0}
        sub_repo.update.assert_awaited_once()
        updated = sub_repo.update.await_args.args[0]
        assert updated.status == SubscriptionStatus.EXPIRED
        assert updated.plan_id == free_plan.id
        assert factory.uow.committed is True
        # System worker iterates every tenant (billing-refactor.md I2/U6).
        assert factory.uow.bypass_filter is True

    @pytest.mark.asyncio
    async def test_no_expired_trials_returns_empty(self, free_plan: PlanEntity) -> None:
        """Should return zeroes when no expired trials exist."""
        repos, sub_repo, plan_repo, _payment_repo = _batch_repos()
        factory = _FakeUoWFactory(repos)
        plan_repo.get_by_plan_type = AsyncMock(return_value=free_plan)
        sub_repo.list_expired_trials = AsyncMock(return_value=[])

        result = await ExpireTrialsBatchCase(uow_factory=factory).execute()

        assert result == {"processed": 0, "succeeded": 0, "failed": 0}
        sub_repo.update.assert_not_called()

    @pytest.mark.asyncio
    async def test_missing_free_plan_skips_batch(self) -> None:
        """Without a FREE plan nothing can be expired — batch is skipped."""
        repos, sub_repo, plan_repo, _payment_repo = _batch_repos()
        factory = _FakeUoWFactory(repos)
        plan_repo.get_by_plan_type = AsyncMock(return_value=None)
        sub_repo.list_expired_trials = AsyncMock(return_value=[_make_sub()])

        result = await ExpireTrialsBatchCase(uow_factory=factory).execute()

        assert result == {"processed": 0, "succeeded": 0, "failed": 0}
        sub_repo.list_expired_trials.assert_not_called()

    @pytest.mark.asyncio
    async def test_handles_update_error_gracefully(self, free_plan: PlanEntity) -> None:
        """A failing subscription is counted as failed; the batch continues."""
        repos, sub_repo, plan_repo, _payment_repo = _batch_repos()
        factory = _FakeUoWFactory(repos)
        plan_repo.get_by_plan_type = AsyncMock(return_value=free_plan)
        first = _make_sub(status=SubscriptionStatus.TRIAL, trial_end_delta=-2)
        second = _make_sub(status=SubscriptionStatus.TRIAL, trial_end_delta=-1)
        sub_repo.list_expired_trials = AsyncMock(return_value=[first, second])

        async def _update(sub: SubscriptionEntity) -> SubscriptionEntity:
            if sub.id == first.id:
                raise ValueError("DB error")
            return sub

        sub_repo.update = AsyncMock(side_effect=_update)

        result = await ExpireTrialsBatchCase(uow_factory=factory).execute()

        assert result == {"processed": 2, "succeeded": 1, "failed": 1}
        assert factory.uow.rolled_back is True
        assert factory.uow.committed is True


# ═══════════════════════════════════════════════════════════════════════════════
# 5.4  monthly_billing_task
# ═══════════════════════════════════════════════════════════════════════════════


class TestMonthlyBillingTask:
    """Task 5.4 — the Celery wrapper around MonthlyBillingCase."""

    MONTHLY_MODULE = "src.billing.infrastructure.workers._monthly_billing_task"

    @patch("{}.MonthlyBillingCase".format(MONTHLY_MODULE))
    @patch("{}.get_shared_mercadopago_client".format(MONTHLY_MODULE))
    def test_task_returns_case_summary(
        self,
        mock_mp_cls: MagicMock,
        mock_case_cls: MagicMock,
    ) -> None:
        """The task returns exactly what the case returns."""
        from src.billing.infrastructure.workers._monthly_billing_task import (
            monthly_billing_task,
        )

        summary = {"processed": 4, "succeeded": 3, "failed": 1}
        mock_case_cls.return_value.execute = AsyncMock(return_value=summary)

        result = monthly_billing_task()

        assert result == summary
        mock_mp_cls.assert_called_once()
        mock_case_cls.assert_called_once()
        mock_case_cls.return_value.execute.assert_awaited_once()

    @patch("{}.MonthlyBillingCase".format(MONTHLY_MODULE))
    @patch("{}.get_shared_mercadopago_client".format(MONTHLY_MODULE))
    def test_mp_client_init_failure_short_circuits(
        self,
        mock_mp_cls: MagicMock,
        mock_case_cls: MagicMock,
    ) -> None:
        """Missing MP credentials: zeroes returned, the case never runs."""
        from src.billing.infrastructure.workers._monthly_billing_task import (
            monthly_billing_task,
        )

        mock_mp_cls.side_effect = PaymentGatewayError(
            message="MP_ACCESS_TOKEN is not configured",
            status_code=0,
        )

        result = monthly_billing_task()

        assert result == {"processed": 0, "succeeded": 0, "failed": 0}
        mock_case_cls.assert_not_called()

    @patch("{}.MonthlyBillingCase".format(MONTHLY_MODULE))
    @patch("{}.get_shared_mercadopago_client".format(MONTHLY_MODULE))
    def test_case_failure_returns_zeroes_without_raising(
        self,
        mock_mp_cls: MagicMock,
        mock_case_cls: MagicMock,
    ) -> None:
        """An unexpected case error is logged and reported as zeroes."""
        from src.billing.infrastructure.workers._monthly_billing_task import (
            monthly_billing_task,
        )

        mock_case_cls.return_value.execute = AsyncMock(side_effect=RuntimeError("boom"))

        result = monthly_billing_task()

        assert result == {"processed": 0, "succeeded": 0, "failed": 0}


# ═══════════════════════════════════════════════════════════════════════════════
# 5.4  MonthlyBillingCase — batch semantics
# ═══════════════════════════════════════════════════════════════════════════════


class TestMonthlyBillingCase:
    """MonthlyBillingCase creates MP preferences for due subscriptions."""

    def _case(self, gateway: MagicMock) -> tuple[MonthlyBillingCase, _FakeUoWFactory, MagicMock, MagicMock, MagicMock]:
        repos, sub_repo, plan_repo, payment_repo = _batch_repos()
        factory = _FakeUoWFactory(repos)
        case = MonthlyBillingCase(
            uow_factory=factory,
            gateway=gateway,
            frontend_url="https://frontend.test",
            webhook_url="https://api.test/billing/webhooks/mercadopago",
        )
        return case, factory, sub_repo, plan_repo, payment_repo

    @pytest.mark.asyncio
    async def test_creates_preferences_for_active_near_end(self, pro_plan: PlanEntity) -> None:
        """Should create MP preference and persist PENDING payment."""
        gateway = MagicMock()
        gateway.create_preference = AsyncMock(
            return_value=PreferenceResult(
                id="pref-999",
                init_point="https://mp.com/checkout/pref-999",
            )
        )
        case, factory, sub_repo, plan_repo, payment_repo = self._case(gateway)

        active_sub = _make_sub(status=SubscriptionStatus.ACTIVE, period_end_delta=3)
        plan_repo.get_by_id = AsyncMock(return_value=pro_plan)
        sub_repo.list_active_near_period_end = AsyncMock(return_value=[active_sub])
        payment_repo.create = AsyncMock()

        result = await case.execute()

        assert result == {"processed": 1, "succeeded": 1, "failed": 0}

        # Verify gateway called
        gateway.create_preference.assert_awaited_once()
        call_kwargs = gateway.create_preference.await_args.kwargs
        assert call_kwargs["items"][0].unit_price == Decimal("15.00")
        assert call_kwargs["external_reference"] == f"{active_sub.tenant_id}:{PlanTypeEntity.PRO.value}"

        # Verify payment persisted
        payment_repo.create.assert_awaited_once()
        payment = payment_repo.create.await_args.args[0]
        assert payment.mp_preference_id == "pref-999"
        assert payment.amount == Decimal("15.00")
        assert factory.uow.committed is True
        # System worker iterates every tenant (billing-refactor.md I2/U6).
        assert factory.uow.bypass_filter is True

    @pytest.mark.asyncio
    async def test_no_subs_near_end_returns_empty(self) -> None:
        """Should return zeroes when no subscriptions are near period end."""
        gateway = MagicMock()
        case, _factory, sub_repo, _plan_repo, _payment_repo = self._case(gateway)
        sub_repo.list_active_near_period_end = AsyncMock(return_value=[])

        result = await case.execute()

        assert result == {"processed": 0, "succeeded": 0, "failed": 0}
        gateway.create_preference.assert_not_called()

    @pytest.mark.asyncio
    async def test_handles_mp_error_gracefully(self, pro_plan: PlanEntity) -> None:
        """A failing subscription is counted as failed; the batch continues."""
        gateway = MagicMock()
        first = _make_sub(status=SubscriptionStatus.ACTIVE, period_end_delta=4)
        second = _make_sub(status=SubscriptionStatus.ACTIVE, period_end_delta=3)

        async def _create_preference(*, items, back_urls, notification_url, external_reference):
            # Only the first subscription's MP call blows up
            if external_reference.startswith(str(first.tenant_id)):
                raise ValueError("MP API error")
            return PreferenceResult(
                id="pref-1",
                init_point="https://mp.com/checkout/pref-1",
            )

        gateway.create_preference = AsyncMock(side_effect=_create_preference)
        case, _factory, sub_repo, plan_repo, payment_repo = self._case(gateway)

        plan_repo.get_by_id = AsyncMock(return_value=pro_plan)
        sub_repo.list_active_near_period_end = AsyncMock(return_value=[first, second])
        payment_repo.create = AsyncMock()

        result = await case.execute()

        assert result == {"processed": 2, "succeeded": 1, "failed": 1}
        # Only the healthy subscription persisted a payment record
        payment_repo.create.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_skips_free_plan_subscriptions(self, free_plan: PlanEntity) -> None:
        """Zero/no-price plans need no billing and are counted as succeeded."""
        gateway = MagicMock()
        case, _factory, sub_repo, plan_repo, payment_repo = self._case(gateway)

        active_sub = _make_sub(status=SubscriptionStatus.ACTIVE, period_end_delta=3)
        plan_repo.get_by_id = AsyncMock(return_value=free_plan)
        sub_repo.list_active_near_period_end = AsyncMock(return_value=[active_sub])
        payment_repo.create = AsyncMock()

        result = await case.execute()

        assert result == {"processed": 1, "succeeded": 1, "failed": 0}
        gateway.create_preference.assert_not_called()
        payment_repo.create.assert_not_called()

    @pytest.mark.asyncio
    async def test_handles_missing_plan_gracefully(self) -> None:
        """A subscription whose plan is missing is counted as failed."""
        gateway = MagicMock()
        case, _factory, sub_repo, plan_repo, _payment_repo = self._case(gateway)

        active_sub = _make_sub(status=SubscriptionStatus.ACTIVE, period_end_delta=3)
        plan_repo.get_by_id = AsyncMock(return_value=None)
        sub_repo.list_active_near_period_end = AsyncMock(return_value=[active_sub])

        result = await case.execute()

        assert result == {"processed": 1, "succeeded": 0, "failed": 1}
        gateway.create_preference.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_gateway_managed_subscriptions(self, pro_plan: PlanEntity) -> None:
        """MP-managed subscriptions auto-charge: they are not billed here."""
        gateway = MagicMock()
        gateway.create_preference = AsyncMock()
        case, _factory, sub_repo, plan_repo, payment_repo = self._case(gateway)

        mp_managed = _make_sub(
            status=SubscriptionStatus.ACTIVE,
            period_end_delta=3,
            gateway_subscription_id="preapp-123",
        )
        plan_repo.get_by_id = AsyncMock(return_value=pro_plan)
        sub_repo.list_active_near_period_end = AsyncMock(return_value=[mp_managed])
        payment_repo.create = AsyncMock()

        result = await case.execute()

        assert result == {"processed": 1, "succeeded": 0, "failed": 0}
        gateway.create_preference.assert_not_called()
        payment_repo.create.assert_not_called()
