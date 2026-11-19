"""Unit tests for rate limiter configuration.

Verifies that the rate limiter module initialises correctly with
per-endpoint limits from settings and exempts health/static paths.
"""

from unittest.mock import MagicMock, patch

from slowapi import Limiter

from src.common.infrastructure.presentation.middlewares.rate_limiter import (
    configure_rate_limiter,
    get_rate_limit_limits,
)


class TestGetRateLimitLimits:
    """get_rate_limit_limits extracts per-endpoint limits from settings."""

    def test_returns_limits_from_settings(self) -> None:
        """Extracts all rate limit settings as a dict."""
        settings = MagicMock()
        settings.RATE_LIMIT_LOGIN = "5/minute"
        settings.RATE_LIMIT_REGISTER = "3/minute"
        settings.RATE_LIMIT_PASSWORD_CHANGE = "3/minute"
        settings.RATE_LIMIT_REFRESH = "10/minute"

        limits = get_rate_limit_limits(settings)
        assert limits["login"] == "5/minute"
        assert limits["register"] == "3/minute"
        assert limits["password_change"] == "3/minute"
        assert limits["refresh"] == "10/minute"

    def test_has_exempt_paths(self) -> None:
        """Health and static paths are included as exempt."""
        from src.common.infrastructure.presentation.middlewares.rate_limiter import (
            EXEMPT_PATHS,
        )

        assert "/health" in EXEMPT_PATHS


class TestConfigureRateLimiter:
    """configure_rate_limiter initialises the Limiter and attaches to the app.

    The current signature is ``configure_rate_limiter(app)`` — it reads the
    module-level ``settings`` object and may rebuild the module-level limiter
    with a Redis backend. The tests patch the module-level settings so
    ``_maybe_switch_to_redis`` keeps the in-memory backend (no Redis probe).
    """

    @staticmethod
    def _patch_settings():
        """Patch the rate_limiter module settings with an in-memory config."""
        settings = MagicMock()
        settings.REDIS_URL = "memory://"
        settings.ENABLE_RATE_LIMIT = True
        settings.RATE_LIMIT_DEFAULT = "100/minute"
        settings.RATE_LIMIT_LOGIN = "5/minute"
        settings.RATE_LIMIT_REGISTER = "3/minute"
        settings.RATE_LIMIT_PASSWORD_CHANGE = "3/minute"
        settings.RATE_LIMIT_REFRESH = "10/minute"
        settings.ENVIRONMENT = "development"
        return patch(
            "src.common.infrastructure.presentation.middlewares.rate_limiter.settings",
            settings,
        )

    def test_returns_limiter_instance(self) -> None:
        """Returns a configured Limiter instance."""
        app = MagicMock()

        with self._patch_settings():
            limiter = configure_rate_limiter(app)

        assert isinstance(limiter, Limiter)

    def test_attaches_limiter_to_app(self) -> None:
        """The limiter is stored on the app state."""
        app = MagicMock()
        app.state = MagicMock()

        with self._patch_settings():
            limiter = configure_rate_limiter(app)

        assert app.state.limiter == limiter
