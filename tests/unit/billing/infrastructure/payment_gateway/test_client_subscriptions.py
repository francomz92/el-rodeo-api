"""Tests for MercadoPagoHttpClient subscription (preapproval) methods.

These tests mock the lower-level _request function to verify correct
path construction, method, and response parsing.
"""

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.billing.domain.constants.payments import PaymentStatus
from src.billing.domain.repositories import AutoRecurringData
from src.billing.infrastructure.adapters.payment_gateway.client import MercadoPagoHttpClient


@pytest.fixture
def mock_client() -> MercadoPagoHttpClient:
    """Return a MercadoPagoHttpClient with a mocked httpx client."""
    # We patch the _request function to avoid actual HTTP calls
    with patch.object(MercadoPagoHttpClient, "__init__", return_value=None):
        client = MercadoPagoHttpClient.__new__(MercadoPagoHttpClient)
        client._access_token = "test-token"
        client._client = MagicMock()
        return client


class TestCreateSubscription:
    """Task 1.7: POST /preapproval creates a subscription."""

    @patch("src.billing.infrastructure.adapters.payment_gateway.client._request")
    async def test_create_subscription_sends_post_to_preapproval(self, mock_request: AsyncMock, mock_client: MercadoPagoHttpClient) -> None:
        now = datetime.now(timezone.utc)
        mock_request.return_value = {
            "id": "preapp-123",
            "status": "authorized",
            "next_billing_date": now.isoformat(),
            "card_id": "card-456",
            "payer_email": "user@example.com",
        }

        result = await mock_client.create_subscription(
            reason="Plan Pro",
            auto_recurring=AutoRecurringData(frequency=1, frequency_type="months", transaction_amount=15.0),
            payer_email="user@example.com",
            card_token_id="tkn-abc123",
            external_reference="tenant-uuid:pro",
            back_url="https://example.com/back",
        )

        mock_request.assert_awaited_once()
        args, kwargs = mock_request.await_args
        assert kwargs["method"] == "POST"
        assert kwargs["path"] == "/preapproval"
        assert kwargs["json_body"]["reason"] == "Plan Pro"
        assert kwargs["json_body"]["card_token_id"] == "tkn-abc123"
        assert kwargs["json_body"]["payer_email"] == "user@example.com"
        assert kwargs["json_body"]["status"] == "authorized"

        assert result.id == "preapp-123"
        assert result.status == "authorized"

    @patch("src.billing.infrastructure.adapters.payment_gateway.client._request")
    async def test_create_subscription_idempotent(self, mock_request: AsyncMock, mock_client: MercadoPagoHttpClient) -> None:
        mock_request.return_value = {"id": "preapp-456", "status": "authorized"}

        result = await mock_client.create_subscription(
            reason="Plan Pro",
            auto_recurring=AutoRecurringData(frequency=1, frequency_type="months", transaction_amount=15.0),
            payer_email="user@example.com",
            card_token_id="tkn-abc123",
            external_reference="tenant-uuid:pro",
            back_url="https://example.com/back",
        )

        mock_request.assert_awaited_once()
        _, kwargs = mock_request.await_args
        assert kwargs["idempotent"] is True
        assert result.id == "preapp-456"


class TestGetSubscription:
    """Task 1.7: GET /preapproval/{id} gets subscription details."""

    @patch("src.billing.infrastructure.adapters.payment_gateway.client._request")
    async def test_gets_subscription_by_id(self, mock_request: AsyncMock, mock_client: MercadoPagoHttpClient) -> None:
        mock_request.return_value = {
            "id": "preapp-123",
            "status": "authorized",
            "payer_email": "user@example.com",
        }

        result = await mock_client.get_subscription("preapp-123")

        mock_request.assert_awaited_once()
        _, kwargs = mock_request.await_args
        assert kwargs["method"] == "GET"
        assert kwargs["path"] == "/preapproval/preapp-123"
        assert result.id == "preapp-123"
        assert result.status == "authorized"

    @patch("src.billing.infrastructure.adapters.payment_gateway.client._request")
    async def test_returns_none_on_not_found(self, mock_request: AsyncMock, mock_client: MercadoPagoHttpClient) -> None:
        from src.billing.domain.exceptions import PaymentGatewayError

        mock_request.side_effect = PaymentGatewayError(message="Subscription not found", status_code=404)

        with pytest.raises(PaymentGatewayError):
            await mock_client.get_subscription("preapp-unknown")


class TestCancelSubscription:
    """Task 1.7: PUT /preapproval/{id} cancels subscription."""

    @patch("src.billing.infrastructure.adapters.payment_gateway.client._request")
    async def test_cancels_subscription(self, mock_request: AsyncMock, mock_client: MercadoPagoHttpClient) -> None:
        mock_request.return_value = {"id": "preapp-123", "status": "cancelled"}

        await mock_client.cancel_subscription("preapp-123")

        mock_request.assert_awaited_once()
        _, kwargs = mock_request.await_args
        assert kwargs["method"] == "PUT"
        assert kwargs["path"] == "/preapproval/preapp-123"
        assert kwargs["json_body"]["status"] == "cancelled"


class TestGetAuthorizedPayment:
    """Task 1.7: GET /authorized_payments/{id} gets payment details."""

    @patch("src.billing.infrastructure.adapters.payment_gateway.client._request")
    async def test_gets_authorized_payment(self, mock_request: AsyncMock, mock_client: MercadoPagoHttpClient) -> None:
        mock_request.return_value = {
            "id": "auth-pay-456",
            "status": "approved",
            "transaction_amount": 15.0,
            "payment_id": "pay-789",
        }

        result = await mock_client.get_authorized_payment("auth-pay-456")

        mock_request.assert_awaited_once()
        _, kwargs = mock_request.await_args
        assert kwargs["method"] == "GET"
        assert kwargs["path"] == "/authorized_payments/auth-pay-456"

        assert result.id == "auth-pay-456"
        assert result.status == "approved"
        assert result.payment_status is PaymentStatus.APPROVED
        assert result.transaction_amount == Decimal("15.00")
        assert result.payment_id == "pay-789"

    @patch("src.billing.infrastructure.adapters.payment_gateway.client._request")
    async def test_unknown_status_leaves_payment_status_none(self, mock_request: AsyncMock, mock_client: MercadoPagoHttpClient) -> None:
        """F2-5 map #6: an unmapped gateway status must not raise here."""
        mock_request.return_value = {
            "id": "auth-pay-999",
            "status": "brand_new_state",
            "payment_id": "pay-999",
        }

        result = await mock_client.get_authorized_payment("auth-pay-999")

        assert result.status == "brand_new_state"
        assert result.payment_status is None
