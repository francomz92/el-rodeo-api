"""Tests for PaymentFailed domain event.

Verifies that the event carries the correct fields and event_type.
"""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from src.billing.domain.events.payment_events import PaymentFailed


class TestPaymentFailedEvent:
    """PaymentFailed carries payment_id, tenant_id, subscription_id, plan_type, amount, failure_reason."""

    def test_creates_with_all_fields(self) -> None:
        """PaymentFailed stores all required fields."""
        payment_id = uuid4()
        tenant_id = uuid4()
        subscription_id = uuid4()
        amount = Decimal("1500.00")
        occurred_at = datetime.now(timezone.utc)

        event = PaymentFailed(
            aggregate_id=payment_id,
            payment_id=payment_id,
            tenant_id=tenant_id,
            subscription_id=subscription_id,
            plan_type="pro",
            amount=amount,
            failure_reason="insufficient_funds",
            occurred_at=occurred_at,
        )

        assert event.event_type == "payment.failed"
        assert event.payment_id == payment_id
        assert event.tenant_id == tenant_id
        assert event.subscription_id == subscription_id
        assert event.plan_type == "pro"
        assert event.amount == amount
        assert event.failure_reason == "insufficient_funds"
        assert event.occurred_at == occurred_at

    def test_backward_compatible_defaults(self) -> None:
        """Existing code that omits optional fields gets sensible defaults."""
        aggregate_id = uuid4()
        event = PaymentFailed(
            aggregate_id=aggregate_id,
            payment_id=uuid4(),
            tenant_id=uuid4(),
            subscription_id=uuid4(),
            plan_type="free",
            amount=Decimal("0.00"),
        )

        assert event.failure_reason is None
        assert event.occurred_at is not None
