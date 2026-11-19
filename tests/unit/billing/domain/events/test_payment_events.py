"""Tests for PaymentReceived domain event enrichment.

Verifies that tenant_id, plan_type, and next_billing_date are
carried correctly in the event payload.
"""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.events.payment_events import PaymentReceived


class TestPaymentReceivedEnrichment:
    """PaymentReceived carries tenant_id, plan_type, next_billing_date."""

    def test_creates_with_new_fields(self) -> None:
        """PaymentReceived stores tenant_id, plan_type, next_billing_date."""
        tenant_id = uuid4()
        plan_type = PlanTypeEntity.PRO
        next_billing = datetime(2025, 7, 15, tzinfo=timezone.utc)
        aggregate_id = uuid4()

        event = PaymentReceived(
            aggregate_id=aggregate_id,
            payment_id=uuid4(),
            amount=Decimal("99.99"),
            currency="ARS",
            tenant_id=tenant_id,
            plan_type=plan_type,
            next_billing_date=next_billing,
        )

        assert event.tenant_id == tenant_id
        assert event.plan_type == plan_type
        assert event.next_billing_date == next_billing

    def test_backward_compatible_defaults_to_none(self) -> None:
        """Existing code that omits new fields gets None defaults."""
        aggregate_id = uuid4()
        event = PaymentReceived(aggregate_id=aggregate_id)

        assert event.tenant_id is None
        assert event.plan_type is None
        assert event.next_billing_date is None

    def test_existing_fields_still_work(self) -> None:
        """Core payment_id, amount, currency remain unchanged."""
        pid = uuid4()
        aggregate_id = uuid4()
        event = PaymentReceived(
            aggregate_id=aggregate_id,
            payment_id=pid,
            amount=Decimal("49.50"),
            currency="USD",
        )

        assert event.payment_id == pid
        assert event.amount == Decimal("49.50")
        assert event.currency == "USD"
        assert event.event_type == "payment.received"

    def test_carries_plan_type_as_any_string_not_only_enum(self) -> None:
        """plan_type accepts str values (e.g. from serialized sources)."""
        aggregate_id = uuid4()
        event = PaymentReceived(
            aggregate_id=aggregate_id,
            plan_type="enterprise",  # str, not PlanType enum
            tenant_id=uuid4(),
            next_billing_date=datetime(2025, 8, 1, tzinfo=timezone.utc),
        )

        assert event.plan_type == "enterprise"
