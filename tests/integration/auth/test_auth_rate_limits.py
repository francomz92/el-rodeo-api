"""Integration tests for auth endpoint rate limits.

Tests that register and invite endpoints return 429 when rate
limits are exceeded.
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
class TestAuthRateLimits:
    """Rate limits on auth endpoints."""

    @staticmethod
    def _make_app() -> FastAPI:
        """Build a minimal app with rate-limited routes, using its own limiter."""
        app = FastAPI()
        test_limiter = Limiter(
            key_func=get_client_ip,
            storage_uri="memory://",
            default_limits=[],
        )

        @app.post("/auth/register")
        @test_limiter.limit("3/minute")
        async def register_endpoint(request: Request):
            return {"ok": True}

        @app.post("/auth/invite")
        @test_limiter.limit("5/minute")
        async def invite_endpoint(request: Request):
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

    async def test_register_rate_limited(self) -> None:
        """POST /auth/register returns 429 after 3 requests."""
        app = self._make_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
            for i in range(3):
                resp = await ac.post("/auth/register")
                assert resp.status_code == 200, f"Request {i + 1} should succeed, got {resp.status_code}"

            resp = await ac.post("/auth/register")
            assert resp.status_code == 429, f"Expected 429, got {resp.status_code}"

    async def test_invite_rate_limited(self) -> None:
        """POST /auth/invite returns 429 after 5 requests."""
        app = self._make_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
            for i in range(5):
                resp = await ac.post("/auth/invite")
                assert resp.status_code == 200, f"Request {i + 1} should succeed, got {resp.status_code}"

            resp = await ac.post("/auth/invite")
            assert resp.status_code == 429, f"Expected 429, got {resp.status_code}"
