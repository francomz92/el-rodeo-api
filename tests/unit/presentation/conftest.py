"""Shared fixtures for presentation-layer unit tests.

Ensures that ``correlation`` and exception-handler modules are loaded
consistently in ``sys.modules``.  ``test_db.py:_fresh_db_module`` clears
ALL ``src.*`` modules from the import cache during its test run.  When a
downstream test file has module-level imports that resolved to copy A,
but a handler module (imported later, potentially via ``unittest.mock.patch``
or inline import) resolves to copy B, the two copies have independent
``ContextVar`` instances and ``@lru_cache`` caches — causing test failures.

This conftest forces a fresh, consistent reload of the affected modules
before every test so that ``set_correlation_id`` and each handler's
``get_correlation_id`` always use the **same** module object.
"""

import sys

import pytest


@pytest.fixture(autouse=True)
def _fresh_modules():
    """Re-import presentation-layer dependencies so all code paths share
    the same module objects.

    Called before every test.  Steps:
    1.  Remove stale entries for ``correlation``, ``logger``, and all
        exception-handler modules from ``sys.modules``.
    2.  Re-import ``correlation`` first (no intra-package deps).
    3.  Re-import all exception-handler modules — this triggers their
        module-level ``configure_logger()``, which calls ``logger.remove()``
        BEFORE any test code runs (preserving the capture-sink contract).
    4.  Re-import the ``rate_limiter`` module (used by ``TestRateLimitExceededHandler``).
    """
    _ensure_fresh_modules()
    yield


def _ensure_fresh_modules():
    """Force a complete reload of the affected modules."""

    _CORRELATION_MOD = "src.common.infrastructure.adapters.correlation"
    _LOGGER_MOD = "src.common.infrastructure.adapters.logger"
    _HANDLER_PREFIX = "src.common.infrastructure.presentation.middlewares.exceptions_handlers"
    _RATE_LIMITER_MOD = "src.common.infrastructure.presentation.middlewares.rate_limiter"

    stale = {_CORRELATION_MOD, _LOGGER_MOD, _RATE_LIMITER_MOD}
    # Collect all exception-handler modules
    stale.update(k for k in sys.modules if k.startswith(_HANDLER_PREFIX))

    # Only act if at least one of our target modules is missing from the
    # cache — this avoids doing expensive work on every single test.
    if any(k not in sys.modules for k in (_CORRELATION_MOD, _LOGGER_MOD)):
        for k in list(sys.modules):
            if k.startswith("src.common.infrastructure.presentation.middlewares"):
                sys.modules.pop(k, None)
            if k.startswith("src.common.infrastructure.adapters"):
                sys.modules.pop(k, None)

        # Re-import in dependency order
        import src.common.infrastructure.adapters.correlation  # noqa: F401
        import src.common.infrastructure.adapters.logger  # noqa: F401
        import src.common.infrastructure.presentation.middlewares.exceptions_handlers.application_errors  # noqa: F401, E501
        import src.common.infrastructure.presentation.middlewares.exceptions_handlers.domain_errors  # noqa: F401, E501
        import src.common.infrastructure.presentation.middlewares.exceptions_handlers.request_validation_error  # noqa: F401, E501

        # Trigger handler-module imports so configure_logger() runs
        # BEFORE any _capture_logs() call.
        import src.common.infrastructure.presentation.middlewares.exceptions_handlers.server_error  # noqa: F401, E501
        import src.common.infrastructure.presentation.middlewares.rate_limiter  # noqa: F401
