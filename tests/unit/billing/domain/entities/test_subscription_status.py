"""Tests for SubscriptionStatus enum — PAUSED was added in Phase 0b."""

from src.billing.domain.constants.subscriptions import SubscriptionStatus


class TestSubscriptionStatus:
    """Task 1.3: SubscriptionStatus includes PAUSED."""

    def test_paused_exists(self) -> None:
        assert hasattr(SubscriptionStatus, "PAUSED")
        assert SubscriptionStatus.PAUSED == "paused"

    def test_all_values(self) -> None:
        expected = {"pending", "trial", "active", "canceled", "expired", "past_due", "paused"}
        values = {v.value for v in SubscriptionStatus}
        assert values == expected

    def test_paused_membership(self) -> None:
        assert SubscriptionStatus("paused") is SubscriptionStatus.PAUSED

    def test_paused_string(self) -> None:
        assert str(SubscriptionStatus.PAUSED) == "paused"
