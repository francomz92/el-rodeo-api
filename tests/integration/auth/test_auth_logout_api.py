"""Integration tests for the logout API endpoint.

These tests use a *real* login flow to get a token and then verify that
logging out invalidates it. The auth override used by other integration
tests is NOT applied here — we need the actual auth chain to be active.

Each test creates its own Redis connection to avoid event-loop conflicts.
"""

from typing import Any
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from main import app
from src.common.infrastructure.adapters.security.hashers import SecurityService
from src.common.infrastructure.core import settings
from src.common.infrastructure.presentation.dependencies.redis import (
    _get_redis_client,
)


@pytest_asyncio.fixture(scope="function")
async def password_user(seed_session: AsyncSession) -> dict[str, Any]:
    """Seed a user with a known password and return credentials + id."""
    from src.auth.infrastructure.persistence.models._user_models import User

    uid = uuid4()
    plain_password = "test-password-123"
    hasher = SecurityService()
    hashed = await hasher.hash_password(plain_password)

    user = User(
        id=uid,
        name="Password Test User",
        dni=uid.hex[:8],
        email=f"pw-{uid.hex[:8]}@example.com",
        password=hashed,
    )
    seed_session.add(user)
    await seed_session.commit()

    return {
        "user_id": str(uid),
        "dni": uid.hex[:8],
        "password": plain_password,
    }


@pytest_asyncio.fixture(scope="function")
async def auth_client(password_user: dict[str, Any]) -> AsyncClient:
    """Client that logs in first, then provides the token as Bearer.

    Does NOT override auth dependencies — uses the real auth flow.
    Overrides the Redis dependency to use a fresh per-test connection.
    """
    # ── Start with a clean Redis test database ────────────────────────
    _cleanup_redis = Redis.from_url(settings.REDIS_URL)
    await _cleanup_redis.flushdb()
    await _cleanup_redis.aclose()

    async def _test_redis():
        redis = Redis.from_url(settings.REDIS_URL)
        try:
            yield redis
        finally:
            await redis.aclose()

    app.dependency_overrides[_get_redis_client] = _test_redis

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
            # Login
            resp = await ac.post(
                "/auth/login",
                json={
                    "dni": password_user["dni"],
                    "password": password_user["password"],
                },
            )
            assert resp.status_code == 200, f"Login failed: {resp.text}"
            token = resp.json()["access_token"]
            ac.headers["Authorization"] = f"Bearer {token}"
            yield ac
    finally:
        app.dependency_overrides.clear()


@pytest_asyncio.fixture(scope="function")
async def cookie_auth_client(password_user: dict[str, Any]) -> AsyncClient:
    """Client logged in via XHR mode (gets cookies set, also Bearer header).

    The logout endpoint requires HTTPBearer (GetOauthToken), so we also
    store the Bearer token for authenticated requests.
    """
    _cleanup_redis = Redis.from_url(settings.REDIS_URL)
    await _cleanup_redis.flushdb()
    await _cleanup_redis.aclose()

    async def _test_redis():
        redis = Redis.from_url(settings.REDIS_URL)
        try:
            yield redis
        finally:
            await redis.aclose()

    app.dependency_overrides[_get_redis_client] = _test_redis

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
            resp = await ac.post(
                "/auth/login",
                json={
                    "dni": password_user["dni"],
                    "password": password_user["password"],
                },
                headers={"X-Requested-With": "XMLHttpRequest"},
            )
            assert resp.status_code == 200, f"Login failed: {resp.text}"
            # Store Bearer token for auth-required endpoints.
            # XHR login returns a message-only body; the access token
            # travels in the HttpOnly cookie.
            access_token = resp.cookies.get("access_token")
            assert access_token, f"access_token cookie missing after login. Headers: {dict(resp.headers)}"
            ac.headers["Authorization"] = f"Bearer {access_token}"
            yield ac
    finally:
        app.dependency_overrides.clear()


def _error_message(response_body: dict) -> str:
    """Extract error message from standard error response format."""
    error = response_body.get("error", {})
    return error.get("message", "")


@pytest.mark.asyncio
class TestLogoutAPI:
    async def test_logout_invalidates_token(self, auth_client: AsyncClient):
        """After logout, the same token returns 401 on protected endpoints."""
        # Act: logout
        resp = await auth_client.post("/auth/logout")
        assert resp.status_code == 200, f"Logout failed: {resp.text}"
        assert resp.json()["message"] == "Sesión cerrada exitosamente"

        # Assert: token is now invalid — try a second logout (needs valid token)
        resp = await auth_client.post("/auth/logout")
        assert resp.status_code == 200, f"Second logout failed: {resp.text}"

        # Also verify a protected endpoint rejects the blacklisted token
        resp = await auth_client.get("/cattle/animals/00000000-0000-0000-0000-000000000000")
        assert resp.status_code == 401, f"Expected 401, got {resp.status_code}: {resp.text}"

    async def test_double_logout_returns_200(self, auth_client: AsyncClient):
        """Logging out twice should still return 200 (idempotent)."""
        resp1 = await auth_client.post("/auth/logout")
        assert resp1.status_code == 200

        resp2 = await auth_client.post("/auth/logout")
        assert resp2.status_code == 200

    async def test_logout_with_valid_token(self, auth_client: AsyncClient):
        """Logout of a valid token succeeds."""
        resp = await auth_client.post("/auth/logout")
        assert resp.status_code == 200

    async def test_protected_endpoint_without_token(self, password_user):
        """Calling a protected endpoint without a token returns 401."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
            resp = await ac.get("/cattle/animals/00000000-0000-0000-0000-000000000000")
            assert resp.status_code == 401

    async def test_logout_without_credentials_returns_200_and_clears_cookies(self):
        """Logout with no access token and no refresh token must not 500 (JD1).

        An XHR request with expired/missing access cookie resolves
        GetOauthToken to None; the handler must tolerate it, return 200,
        and still clear the auth cookies.
        """
        _cleanup_redis = Redis.from_url(settings.REDIS_URL)
        await _cleanup_redis.flushdb()
        await _cleanup_redis.aclose()

        async def _test_redis():
            redis = Redis.from_url(settings.REDIS_URL)
            try:
                yield redis
            finally:
                await redis.aclose()

        app.dependency_overrides[_get_redis_client] = _test_redis

        transport = ASGITransport(app=app)
        try:
            async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
                resp = await ac.post(
                    "/auth/logout",
                    headers={"X-Requested-With": "XMLHttpRequest"},
                )
                assert resp.status_code == 200, f"Expected 200 for credential-less logout, got {resp.status_code}: {resp.text}"
                assert resp.json()["message"] == "Sesión cerrada exitosamente"

                # Cookie clearing must still run on the XHR path
                set_cookie = resp.headers.get("set-cookie", "")
                assert "access_token=" in set_cookie, f"Expected access_token clearance. Headers: {dict(resp.headers)}"
                assert "Max-Age=0" in set_cookie or "max-age=0" in set_cookie.lower(), f"Expected Max-Age=0. Got: {set_cookie}"
        finally:
            app.dependency_overrides.clear()

    async def test_refresh_with_non_exact_xhr_header_returns_tokens_in_body(self, password_user: dict[str, Any]) -> None:
        """X-Requested-With must match exactly "XMLHttpRequest" for cookies (JD4).

        Any other value ("1", "xhr", ...) is a non-XHR client: tokens come
        back in the body and no auth cookies are set.
        """

        async def _test_redis():
            redis = Redis.from_url(settings.REDIS_URL)
            try:
                yield redis
            finally:
                await redis.aclose()

        app.dependency_overrides[_get_redis_client] = _test_redis

        transport = ASGITransport(app=app)
        try:
            async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
                resp = await ac.post(
                    "/auth/login",
                    json={
                        "dni": password_user["dni"],
                        "password": password_user["password"],
                    },
                )
                assert resp.status_code == 200, f"Login failed: {resp.text}"
                refresh_token = resp.json()["refresh_token"]

                resp = await ac.post(
                    "/auth/refresh",
                    json={"refresh_token": refresh_token},
                    headers={"X-Requested-With": "1"},
                )
                assert resp.status_code == 200, f"Refresh failed: {resp.text}"
                body = resp.json()
                assert "access_token" in body, f"Expected tokens in body for non-XHR client. Got: {body}"
                assert "refresh_token" in body, f"Expected tokens in body for non-XHR client. Got: {body}"
                set_cookie = resp.headers.get("set-cookie", "")
                assert "access_token=" not in set_cookie, f"Non-XHR refresh must not set cookies. Got: {set_cookie}"
        finally:
            app.dependency_overrides.clear()

    async def test_logout_with_non_exact_xhr_header_does_not_clear_cookies(self, password_user: dict[str, Any]) -> None:
        """Logout with X-Requested-With "1" must not clear cookies (JD4 alignment)."""

        async def _test_redis():
            redis = Redis.from_url(settings.REDIS_URL)
            try:
                yield redis
            finally:
                await redis.aclose()

        app.dependency_overrides[_get_redis_client] = _test_redis

        transport = ASGITransport(app=app)
        try:
            async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
                resp = await ac.post(
                    "/auth/login",
                    json={
                        "dni": password_user["dni"],
                        "password": password_user["password"],
                    },
                )
                assert resp.status_code == 200, f"Login failed: {resp.text}"
                access_token = resp.json()["access_token"]

                ac.headers["Authorization"] = f"Bearer {access_token}"
                resp = await ac.post(
                    "/auth/logout",
                    headers={"X-Requested-With": "1"},
                )
                assert resp.status_code == 200, f"Logout failed: {resp.text}"
                set_cookie = resp.headers.get("set-cookie", "")
                assert "access_token=" not in set_cookie, f"Non-XHR logout must not clear cookies. Got: {set_cookie}"
        finally:
            app.dependency_overrides.clear()

    async def test_logout_with_garbage_bearer_and_valid_refresh_revokes_refresh(self, password_user: dict[str, Any]) -> None:
        """A garbage access token must not keep the refresh token alive (JD5).

        The refresh token is revoked first, independent of access-token
        state, so POST /auth/refresh with it afterwards must return 401.
        """

        async def _test_redis():
            redis = Redis.from_url(settings.REDIS_URL)
            try:
                yield redis
            finally:
                await redis.aclose()

        app.dependency_overrides[_get_redis_client] = _test_redis

        transport = ASGITransport(app=app)
        try:
            async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
                resp = await ac.post(
                    "/auth/login",
                    json={
                        "dni": password_user["dni"],
                        "password": password_user["password"],
                    },
                )
                assert resp.status_code == 200, f"Login failed: {resp.text}"
                refresh_token = resp.json()["refresh_token"]

                # Expired/garbage access token + valid refresh token in body
                ac.headers["Authorization"] = "Bearer not-a-real-jwt"
                resp = await ac.post(
                    "/auth/logout",
                    json={"refresh_token": refresh_token},
                )
                assert resp.status_code == 200, f"Logout failed: {resp.text}"

                # The refresh token must be revoked despite the broken access token
                del ac.headers["Authorization"]
                resp = await ac.post(
                    "/auth/refresh",
                    json={"refresh_token": refresh_token},
                )
                assert resp.status_code == 401, f"Expected 401 for revoked refresh token, got {resp.status_code}: {resp.text}"
        finally:
            app.dependency_overrides.clear()

    async def test_logout_with_garbage_refresh_token_still_blacklists(self, auth_client: AsyncClient):
        """A decodable-but-invalid refresh token must not keep the access token alive."""
        resp = await auth_client.post("/auth/logout", json={"refresh_token": "not-a-jwt"})
        assert resp.status_code == 200, f"Logout failed: {resp.text}"

        # The access token must be blacklisted despite the unusable refresh token
        resp = await auth_client.get("/cattle/animals/00000000-0000-0000-0000-000000000000")
        assert resp.status_code == 401, f"Expected 401 for blacklisted token, got {resp.status_code}: {resp.text}"

    async def test_logout_with_malformed_body_returns_200(self, auth_client: AsyncClient):
        """A malformed JSON body must not crash logout (defensive refresh extraction)."""
        resp = await auth_client.post(
            "/auth/logout",
            content="{invalid",
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code == 200, f"Logout failed: {resp.text}"
        assert resp.json()["message"] == "Sesión cerrada exitosamente"

    async def test_logout_clears_cookies(self, cookie_auth_client: AsyncClient):
        """Logout clears auth cookies (Set-Cookie with max-age=0)."""
        # Note: cookie_auth_client fixture already sets up Redis override.
        # The XHR header marks this as a browser client — cookie clearing
        # only happens for XHR requests.
        resp = await cookie_auth_client.post(
            "/auth/logout",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert resp.status_code == 200, f"Logout failed: {resp.text}"

        set_cookie = resp.headers.get("set-cookie", "")
        assert "access_token=" in set_cookie, f"Expected access_token cookie in Set-Cookie. Headers: {dict(resp.headers)}"
        assert "Max-Age=0" in set_cookie or "max-age=0" in set_cookie.lower(), f"Expected Max-Age=0 for cookie clearance. Got: {set_cookie}"

    # Note: logout revokes refresh tokens. We test this indirectly through
    # test_logout_revokes_refresh_tokens below, which captures the refresh
    # token before logout and then attempts to use it.

    async def test_logout_revokes_refresh_tokens(self, password_user: dict[str, Any]) -> None:
        """After logout, the refresh token is revoked and cannot be used."""

        # Setup: clean Redis + login to get tokens
        async def _test_redis():
            redis = Redis.from_url(settings.REDIS_URL)
            try:
                yield redis
            finally:
                await redis.aclose()

        app.dependency_overrides[_get_redis_client] = _test_redis

        transport = ASGITransport(app=app)
        try:
            async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
                # Login
                resp = await ac.post(
                    "/auth/login",
                    json={
                        "dni": password_user["dni"],
                        "password": password_user["password"],
                    },
                )
                assert resp.status_code == 200, f"Login failed: {resp.text}"
                body = resp.json()
                access_token = body["access_token"]
                refresh_token = body["refresh_token"]

                # Set auth header
                ac.headers["Authorization"] = f"Bearer {access_token}"

                # Logout — non-XHR mode sends the refresh token in the body
                resp = await ac.post(
                    "/auth/logout",
                    json={"refresh_token": refresh_token},
                )
                assert resp.status_code == 200, f"Logout failed: {resp.text}"

                # Now try to use the refresh token (it should be revoked)
                # Remove auth header since refresh doesn't need Bearer
                del ac.headers["Authorization"]
                resp = await ac.post(
                    "/auth/refresh",
                    json={"refresh_token": refresh_token},
                )
                assert resp.status_code == 401, f"Expected 401 for revoked refresh token, got {resp.status_code}: {resp.text}"
                msg = _error_message(resp.json())
                assert any(kw in msg.lower() for kw in ["expired", "revoked", "invalid"]), f"Unexpected error message: {msg}"
        finally:
            app.dependency_overrides.clear()
