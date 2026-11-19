"""Tests for the MercadoPago webhook router (`routers/_webhooks.py`).

The router delegates all IPN handling to ``HandleIpnCase`` (wired through
``webhook_dependencies._get_handle_ipn_case``), so the case is mocked here:
these tests cover routing, required params/headers and the synchronous
signature check the router performs before spawning the background task.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.billing.application.uses_cases.webhook_cases.handle_ipn_case import (
    HandleIpnCase,
)
from src.billing.infrastructure.presentation.dependencies.webhook_dependencies import (
    _get_handle_ipn_case,
)
from src.billing.infrastructure.presentation.routers._webhooks import webhook_router
from src.common.infrastructure.presentation.middlewares.exceptions_handlers import (
    configure_exception_handlers,
)


@pytest.fixture
def mock_handle_ipn_case() -> MagicMock:
    """Mocked HandleIpnCase: signature valid, execute is a coroutine."""
    case = MagicMock(spec=HandleIpnCase)
    case.validate_signature = MagicMock(return_value=True)
    case.execute = AsyncMock()
    return case


@pytest.fixture
def app(mock_handle_ipn_case: MagicMock) -> FastAPI:
    """Create a FastAPI app with just the webhook router."""
    application = FastAPI()
    configure_exception_handlers(application)  # same wiring as the real app
    application.include_router(webhook_router)

    # Override the HandleIpnCase dependency with the mock
    application.dependency_overrides[_get_handle_ipn_case] = lambda: mock_handle_ipn_case

    return application


@pytest.fixture
async def client(app: FastAPI) -> AsyncClient:
    """Create an async test client."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


class TestWebhookRouter:
    """Tests for POST /billing/webhooks/mercadopago."""

    @pytest.mark.asyncio
    async def test_webhook_returns_200(self, client: AsyncClient) -> None:
        """A valid webhook request returns 200 OK."""
        response = await client.post(
            "/billing/webhooks/mercadopago?topic=payment&id=pay-123",
            headers={
                "x-signature": "ts=123456|v1=abc123",
                "x-request-id": "req-abc",
            },
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_webhook_without_signature_returns_422(self, client: AsyncClient) -> None:
        """Webhook without signature headers is rejected (required)."""
        response = await client.post(
            "/billing/webhooks/mercadopago?topic=payment&id=pay-123",
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_webhook_with_invalid_signature_returns_401(
        self,
        app: FastAPI,
        mock_handle_ipn_case: MagicMock,
    ) -> None:
        """Synchronous signature validation rejects forged requests with 401."""
        mock_handle_ipn_case.validate_signature = MagicMock(return_value=False)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/billing/webhooks/mercadopago?topic=payment&id=pay-123",
                headers={
                    "x-signature": "ts=123456|v1=forged",
                    "x-request-id": "req-abc",
                },
            )
        assert response.status_code == 401
        mock_handle_ipn_case.execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_valid_signature_defers_processing(
        self,
        client: AsyncClient,
        mock_handle_ipn_case: MagicMock,
    ) -> None:
        """A valid request returns 200 immediately and defers to the case."""
        response = await client.post(
            "/billing/webhooks/mercadopago?topic=payment&id=pay-123",
            headers={
                "x-signature": "ts=123456|v1=abc123",
                "x-request-id": "req-abc",
            },
        )
        assert response.status_code == 200
        mock_handle_ipn_case.validate_signature.assert_called_once_with(
            x_signature="ts=123456|v1=abc123",
            x_request_id="req-abc",
            data_id="pay-123",
        )

    @pytest.mark.asyncio
    async def test_webhook_with_invalid_topic_returns_200(self, client: AsyncClient) -> None:
        """Even an unsupported topic returns 200 (MP expects this)."""
        response = await client.post(
            "/billing/webhooks/mercadopago?topic=unknown&id=123",
            headers={
                "x-signature": "ts=123|v1=valid",
                "x-request-id": "req-abc",
            },
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_webhook_with_merchant_order_returns_200(self, client: AsyncClient) -> None:
        """Merchant order topic also returns 200 (handled in future)."""
        response = await client.post(
            "/billing/webhooks/mercadopago?topic=merchant_order&id=123",
            headers={
                "x-signature": "ts=123|v1=valid",
                "x-request-id": "req-abc",
            },
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_webhook_without_topic_returns_422(self, client: AsyncClient) -> None:
        """Missing required 'topic' query param returns 422."""
        response = await client.post(
            "/billing/webhooks/mercadopago?id=pay-123",
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_webhook_without_id_returns_422(self, client: AsyncClient) -> None:
        """Missing required 'id' query param returns 422."""
        response = await client.post(
            "/billing/webhooks/mercadopago?topic=payment",
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_webhook_allows_only_post(self, client: AsyncClient) -> None:
        """GET on the webhook endpoint returns 405 (method not allowed)."""
        response = await client.get(
            "/billing/webhooks/mercadopago?topic=payment&id=pay-123",
        )
        assert response.status_code == 405
