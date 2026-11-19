"""Tests for IPaymentGateway port — new subscription dataclasses and methods."""

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from src.billing.domain.constants.payments import PaymentStatus
from src.billing.domain.repositories._payment_gateway_port import (
    AuthorizedPaymentResult,
    SubscriptionResult,
)


class TestSubscriptionResult:
    """Task 1.1: SubscriptionResult frozen dataclass."""

    def test_construct_with_all_fields(self) -> None:
        now = datetime.now(timezone.utc)
        result = SubscriptionResult(
            id="preapp-123",
            status="authorized",
            next_billing_date=now,
            billing_date=now,
            card_id="card-456",
            payer_email="user@example.com",
        )
        assert result.id == "preapp-123"
        assert result.status == "authorized"
        assert result.next_billing_date == now
        assert result.billing_date == now
        assert result.card_id == "card-456"
        assert result.payer_email == "user@example.com"

    def test_construct_with_minimal_fields(self) -> None:
        result = SubscriptionResult(id="preapp-123", status="authorized")
        assert result.id == "preapp-123"
        assert result.status == "authorized"
        assert result.next_billing_date is None
        assert result.billing_date is None
        assert result.card_id is None
        assert result.payer_email is None

    def test_is_frozen(self) -> None:
        result = SubscriptionResult(id="preapp-123", status="authorized")
        with pytest.raises(FrozenInstanceError):
            result.id = "changed"  # type: ignore[misc]


class TestAuthorizedPaymentResult:
    """Task 1.1: AuthorizedPaymentResult frozen dataclass."""

    def test_construct_with_all_fields(self) -> None:
        now = datetime.now(timezone.utc)
        result = AuthorizedPaymentResult(
            id="auth-pay-456",
            status="approved",
            preapproval_id="preapproval-123",
            transaction_amount=Decimal("15.00"),
            payment_id="pay-789",
            next_billing_date=now,
        )
        assert result.id == "auth-pay-456"
        assert result.status == "approved"
        assert result.preapproval_id == "preapproval-123"
        assert result.transaction_amount == Decimal("15.00")
        assert result.payment_id == "pay-789"
        assert result.next_billing_date == now

    def test_construct_with_payment_status(self) -> None:
        """F2-5 map #6: the adapter-populated domain status rides on the result."""
        result = AuthorizedPaymentResult(
            id="auth-pay-456",
            status="approved",
            payment_status=PaymentStatus.APPROVED,
            preapproval_id="preapproval-123",
        )
        assert result.payment_status is PaymentStatus.APPROVED

    def test_payment_status_defaults_to_none(self) -> None:
        result = AuthorizedPaymentResult(id="auth-pay-456", status="approved", preapproval_id="preapproval-123")
        assert result.payment_status is None

    def test_construct_with_minimal_fields(self) -> None:
        result = AuthorizedPaymentResult(id="auth-pay-456", status="approved", preapproval_id="preapproval-123")
        assert result.id == "auth-pay-456"
        assert result.status == "approved"
        assert result.preapproval_id == "preapproval-123"
        assert result.transaction_amount is None
        assert result.payment_id is None
        assert result.next_billing_date is None

    def test_is_frozen(self) -> None:
        result = AuthorizedPaymentResult(id="auth-pay-456", status="approved", preapproval_id="preapproval-123")
        with pytest.raises(FrozenInstanceError):
            result.id = "changed"  # type: ignore[misc]
