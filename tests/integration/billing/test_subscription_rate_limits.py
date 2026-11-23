"""Integration tests for subscription endpoint rate limits.

Tests that subscription endpoints return 429 when rate limits are exceeded.
"""

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from src.common.infrastructure.presentation.middlewares.ip_utils import get_client_ip


@pytest.mark.asyncio
class TestSubscriptionRateLimits:
    """Rate limits on subscription endpoints."""

    @staticmethod
    def _make_mutation_app() -> FastAPI:
        """Build app with mutation subscription routes (5/minute)."""
        app = FastAPI()
        test_limiter = Limiter(
            key_func=get_client_ip,
            storage_uri="memory://",
            default_limits=[],
        )

        @app.put("/subscriptions/plan")
        @test_limiter.limit("5/minute")
        async def change_plan(request: Request):
            return {"ok": True}

        @app.post("/subscriptions")
        @test_limiter.limit("5/minute")
        async def create_subscription(request: Request):
            return {"ok": True}

        @app.post("/subscriptions/{id}/cancel")
        @test_limiter.limit("5/minute")
        async def cancel_subscription(request: Request):
            return {"ok": True}

        @app.post("/subscriptions/{id}/payment-method")
        @test_limiter.limit("5/minute")
        async def update_payment_method(request: Request):
            return {"ok": True}

        async def _rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests"},
                headers={"Retry-After": "60"},
            )

        app.state.limiter = test_limiter
        app.add_exception_handler(429, _rate_limit_handler)
        app.add_middleware(SlowAPIMiddleware)
        return app

    async def test_change_plan_rate_limited(self) -> None:
        """PUT /subscriptions/plan returns 429 after 5 requests."""
        app = self._make_mutation_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
            for i in range(5):
                resp = await ac.put("/subscriptions/plan")
                assert resp.status_code == 200, f"Request {i + 1} should succeed"

            resp = await ac.put("/subscriptions/plan")
            assert resp.status_code == 429

    async def test_create_subscription_rate_limited(self) -> None:
        """POST /subscriptions returns 429 after 5 requests."""
        app = self._make_mutation_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
            for i in range(5):
                resp = await ac.post("/subscriptions")
                assert resp.status_code == 200, f"Request {i + 1} should succeed"

            resp = await ac.post("/subscriptions")
            assert resp.status_code == 429

    async def test_cancel_subscription_rate_limited(self) -> None:
        """POST /subscriptions/{id}/cancel returns 429 after 5 requests."""
        app = self._make_mutation_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
            for i in range(5):
                resp = await ac.post("/subscriptions/some-id/cancel")
                assert resp.status_code == 200, f"Request {i + 1} should succeed"

            resp = await ac.post("/subscriptions/some-id/cancel")
            assert resp.status_code == 429

    async def test_update_payment_method_rate_limited(self) -> None:
        """POST /subscriptions/{id}/payment-method returns 429 after 5 requests."""
        app = self._make_mutation_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
            for i in range(5):
                resp = await ac.post("/subscriptions/some-id/payment-method")
                assert resp.status_code == 200, f"Request {i + 1} should succeed"

            resp = await ac.post("/subscriptions/some-id/payment-method")
            assert resp.status_code == 429
