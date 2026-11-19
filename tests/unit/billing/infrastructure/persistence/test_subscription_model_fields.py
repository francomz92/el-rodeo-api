"""Tests for SubscriptionModel — new columns added in Phase 0b."""

from src.billing.infrastructure.persistence.models._subscriptions import (
    Subscription,
)


class TestSubscriptionModelNewColumns:
    """Task 1.5: SubscriptionModel has billing_date, next_billing_date, gateway_card_id."""

    def test_new_columns_defined(self) -> None:
        """Verify the new columns exist on the model class."""
        assert hasattr(Subscription, "billing_date")
        assert hasattr(Subscription, "next_billing_date")
        assert hasattr(Subscription, "gateway_card_id")

    def test_new_columns_nullable(self) -> None:
        """Verify nullable=True for the new columns via column info."""
        billing_date_col = Subscription.__mapper__.columns["billing_date"]
        next_billing_date_col = Subscription.__mapper__.columns["next_billing_date"]
        gateway_card_id_col = Subscription.__mapper__.columns["gateway_card_id"]

        assert billing_date_col.nullable
        assert next_billing_date_col.nullable
        assert gateway_card_id_col.nullable
