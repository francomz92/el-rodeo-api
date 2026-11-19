"""F2-4 map #6 (odd/tasks/billing-refactor.md): status split at the HTTP raise sites.

``upstream_status`` carries the gateway's HTTP status, ``status_code`` keeps
mirroring it (our response echoes the upstream status — pre-F2-4 contract),
and transport failures use the named ``NO_RESPONSE_STATUS`` sentinel with no
upstream status.
"""

import httpx
import pytest

from src.billing.domain.exceptions import PaymentGatewayError
from src.billing.infrastructure.adapters.payment_gateway.http import request


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url="https://api.mercadopago.com",
    )


class TestHttpRaiseSites:
    async def test_upstream_4xx_keeps_status_and_upstream_in_sync(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(404, json={"message": "not found"})

        async with _client(handler) as client:
            with pytest.raises(PaymentGatewayError) as exc_info:
                await request(client, "GET", "/v1/payments/1")

        assert exc_info.value.status_code == 404
        assert exc_info.value.upstream_status == 404
        assert exc_info.value.gateway_error == "not found"

    async def test_upstream_5xx_after_retries_carries_upstream_status(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, json={"message": "overloaded"})

        async with _client(handler) as client:
            with pytest.raises(PaymentGatewayError) as exc_info:
                await request(client, "GET", "/v1/payments/1", max_retries=1)

        assert exc_info.value.status_code == 503
        assert exc_info.value.upstream_status == 503

    async def test_timeout_uses_named_sentinel_without_upstream_status(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.TimeoutException("timed out")

        async with _client(handler) as client:
            with pytest.raises(PaymentGatewayError) as exc_info:
                await request(client, "GET", "/v1/payments/1", max_retries=1)

        assert exc_info.value.status_code == PaymentGatewayError.NO_RESPONSE_STATUS
        assert exc_info.value.upstream_status is None

    async def test_transport_error_uses_named_sentinel_without_upstream_status(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused")

        async with _client(handler) as client:
            with pytest.raises(PaymentGatewayError) as exc_info:
                await request(client, "GET", "/v1/payments/1", max_retries=1)

        assert exc_info.value.status_code == PaymentGatewayError.NO_RESPONSE_STATUS
        assert exc_info.value.upstream_status is None
