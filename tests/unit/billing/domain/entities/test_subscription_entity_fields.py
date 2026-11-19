"""Tests for Subscription entity — new fields added in Phase 0b."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.subscriptions import SubscriptionEntity


class TestSubscriptionNewFields:
    """Task 1.4: SubscriptionEntity has billing_date, next_billing_date, gateway_card_id."""

    def test_new_fields_default_to_none(self) -> None:
        """billing_date, next_billing_date, gateway_card_id default to None."""
        sub = SubscriptionEntity(
            id=uuid4(),
            tenant_id=uuid4(),
            plan_id=uuid4(),
            status=SubscriptionStatus.ACTIVE,
            current_period_start=datetime.now(timezone.utc),
            current_period_end=datetime.now(timezone.utc) + timedelta(days=30),
        )
        assert sub.billing_date is None
        assert sub.next_billing_date is None
        assert sub.gateway_card_id is None

    def test_new_fields_can_be_set(self) -> None:
        now = datetime.now(timezone.utc)
        sub = SubscriptionEntity(
            id=uuid4(),
            tenant_id=uuid4(),
            plan_id=uuid4(),
            status=SubscriptionStatus.ACTIVE,
            current_period_start=datetime.now(timezone.utc),
            current_period_end=now + timedelta(days=30),
            billing_date=now,
            next_billing_date=now,
            gateway_card_id="1234",
        )
        assert sub.billing_date == now
        assert sub.next_billing_date == now
        assert sub.gateway_card_id == "1234"

    def test_dataclass_replace_works_with_new_fields(self) -> None:
        from dataclasses import replace

        now = datetime.now(timezone.utc)
        sub = SubscriptionEntity(
            id=uuid4(),
            tenant_id=uuid4(),
            plan_id=uuid4(),
            status=SubscriptionStatus.ACTIVE,
            current_period_start=datetime.now(timezone.utc),
            current_period_end=now + timedelta(days=30),
        )
        updated = replace(sub, next_billing_date=now, gateway_card_id="5678")
        assert updated.next_billing_date == now
        assert updated.gateway_card_id == "5678"
        assert sub.next_billing_date is None  # original unchanged
