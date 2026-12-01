"""Tests for SubscriptionStatus and Subscription domain entities."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.subscriptions import SubscriptionEntity


class TestSubscriptionStatus:
    """Task 1.6: SubscriptionStatus enum."""

    def test_values(self) -> None:
        assert SubscriptionStatus.TRIAL == "trial"
        assert SubscriptionStatus.ACTIVE == "active"
        assert SubscriptionStatus.CANCELED == "canceled"
        assert SubscriptionStatus.EXPIRED == "expired"
        assert SubscriptionStatus.PAST_DUE == "past_due"

    def test_string_conversion(self) -> None:
        assert str(SubscriptionStatus.TRIAL) == "trial"
        assert str(SubscriptionStatus.ACTIVE) == "active"
        assert str(SubscriptionStatus.CANCELED) == "canceled"
        assert str(SubscriptionStatus.EXPIRED) == "expired"
        assert str(SubscriptionStatus.PAST_DUE) == "past_due"

    def test_membership(self) -> None:
        assert SubscriptionStatus("trial") is SubscriptionStatus.TRIAL
        assert SubscriptionStatus("active") is SubscriptionStatus.ACTIVE
        assert SubscriptionStatus("canceled") is SubscriptionStatus.CANCELED
        assert SubscriptionStatus("expired") is SubscriptionStatus.EXPIRED
        assert SubscriptionStatus("past_due") is SubscriptionStatus.PAST_DUE


class TestSubscriptionIsExpired:
    """S7: a TRIAL closes on ``trial_end``, which it is not required to mirror
    in ``current_period_end``."""

    def test_trial_is_expired_when_trial_end_passed_without_period_end(self) -> None:
        now = datetime.now(timezone.utc)
        sub = SubscriptionEntity(
            id=uuid4(),
            tenant_id=uuid4(),
            plan_id=uuid4(),
            status=SubscriptionStatus.TRIAL,
            current_period_start=now - timedelta(days=20),
            current_period_end=None,
            trial_end=now - timedelta(days=1),
        )

        assert sub.is_expired() is True

    def test_running_trial_is_not_expired(self) -> None:
        now = datetime.now(timezone.utc)
        sub = SubscriptionEntity(
            id=uuid4(),
            tenant_id=uuid4(),
            plan_id=uuid4(),
            status=SubscriptionStatus.TRIAL,
            current_period_start=now - timedelta(days=1),
            current_period_end=None,
            trial_end=now + timedelta(days=13),
        )

        assert sub.is_expired() is False

    def test_trial_without_any_end_date_is_expired(self) -> None:
        """R3-3: a TRIAL with neither trial_end nor current_period_end grants nothing.

        Fail-closed: a trial with no end date is not a valid trial, so the
        request-time gate must deny it instead of granting the plan forever.
        """
        now = datetime.now(timezone.utc)
        sub = SubscriptionEntity(
            id=uuid4(),
            tenant_id=uuid4(),
            plan_id=uuid4(),
            status=SubscriptionStatus.TRIAL,
            current_period_start=now - timedelta(days=1),
            current_period_end=None,
            trial_end=None,
        )

        assert sub.is_expired() is True

    def test_is_expired_honours_the_reference_instant(self) -> None:
        """R1: the decision takes its reference clock instead of reading the process clock."""
        trial_end = datetime.now(timezone.utc) + timedelta(days=5)
        sub = SubscriptionEntity(
            id=uuid4(),
            tenant_id=uuid4(),
            plan_id=uuid4(),
            status=SubscriptionStatus.TRIAL,
            current_period_start=trial_end - timedelta(days=15),
            current_period_end=None,
            trial_end=trial_end,
        )

        assert sub.is_expired(now=trial_end - timedelta(seconds=1)) is False
        assert sub.is_expired(now=trial_end + timedelta(seconds=1)) is True


class TestSubscription:
    """Task 1.7: SubscriptionEntity dataclass."""

    def test_construct_with_trial(self) -> None:
        sub_id = uuid4()
        tenant_id = uuid4()
        plan_id = uuid4()
        now = datetime.now(timezone.utc)
        trial_end = now + timedelta(days=14)
        sub = SubscriptionEntity(
            id=sub_id,
            tenant_id=tenant_id,
            plan_id=plan_id,
            status=SubscriptionStatus.TRIAL,
            current_period_start=now,
            current_period_end=trial_end,
            trial_end=trial_end,
        )
        assert sub.id == sub_id
        assert sub.tenant_id == tenant_id
        assert sub.plan_id == plan_id
        assert sub.status == SubscriptionStatus.TRIAL
        assert sub.current_period_start == now
        assert sub.current_period_end == trial_end
        assert sub.trial_end == trial_end
        assert sub.canceled_at is None
        assert sub.metadata is None

    def test_construct_active(self) -> None:
        sub_id = uuid4()
        tenant_id = uuid4()
        plan_id = uuid4()
        now = datetime.now(timezone.utc)
        period_end = now + timedelta(days=30)
        sub = SubscriptionEntity(
            id=sub_id,
            tenant_id=tenant_id,
            plan_id=plan_id,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=now,
            current_period_end=period_end,
        )
        assert sub.status == SubscriptionStatus.ACTIVE
        assert sub.trial_end is None
        assert sub.canceled_at is None
        assert sub.current_period_end == period_end

    def test_construct_with_metadata(self) -> None:
        sub_id = uuid4()
        tenant_id = uuid4()
        plan_id = uuid4()
        now = datetime.now(timezone.utc)
        metadata = {"animals_count": 10, "used_storage_mb": 50}
        sub = SubscriptionEntity(
            id=sub_id,
            tenant_id=tenant_id,
            plan_id=plan_id,
            status=SubscriptionStatus.ACTIVE,
            current_period_start=now,
            current_period_end=now + timedelta(days=30),
            metadata=metadata,
        )
        assert sub.metadata == metadata
