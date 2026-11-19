"""Unit tests for database connection engine configuration.

These tests verify that the async engine is created with the correct
pool settings drawn from the application Settings object.
"""

import os
import sys
from unittest.mock import patch

# Required env vars for Settings instantiation.
_MIN_ENV = {
    "DB_URL": "postgresql+asyncpg://test:test@localhost:5432/test",
    "SECRET": "test-secret-key-for-testing",
    "ENVIRONMENT": "development",
    "JWT_ALGORITHM": "HS256",
    "SMTP_SERVER": "smtp.test.com",
    "SMTP_PORT": "587",
    "SMTP_USER": "test@test.com",
    "SMTP_PASSWORD": "testpass",
    "DOMAIN": "http://test.com",
    "BROKER_URL": "redis://localhost:6380/0",
    "RESULT_BACKEND_URL": "redis://localhost:6380/0",
    "REDIS_URL": "redis://localhost:6380/0",
    # Required Settings fields with no model defaults:
    "DB_POOL_RECYCLE": "3600",
    "COOKIE_DOMAIN": "",
    # Pool sizing is derived from WORKERS in db.py:
    "WORKERS": "1",
}


def _fresh_db_module(env: dict[str, str]):
    """Reimport the db module under the given environment, then restore state.

    1. Snapshot every ``src.*`` entry in sys.modules.
    2. Clear the full ``src`` module chain so that import re-executes every
       module in the dependency tree with fresh env — parent packages
       otherwise retain stale submodule references.
    3. Patch os.environ with the provided dict (clear=True prevents .env
       interference) and import the db module.
    4. ALWAYS restore the snapshot afterwards: the freshly imported modules
       must not leak into sys.modules, or every module imported before this
       test keeps referencing the first-generation functions while later
       patches hit the second-generation module — silently unpatched.
    """
    saved = {
        k: v
        for k, v in sys.modules.items()
        if k == "src" or k.startswith("src.")
    }
    for k in list(sys.modules):
        if k == "src" or k.startswith("src."):
            sys.modules.pop(k, None)

    try:
        with patch.dict(os.environ, env, clear=True):
            import src.common.infrastructure.persistence.connections.db as db_module  # noqa: F811
    finally:
        for k in list(sys.modules):
            if k == "src" or k.startswith("src."):
                sys.modules.pop(k, None)
        sys.modules.update(saved)
    return db_module


# ── Tests ──────────────────────────────────────────────────────────────────


@patch("sqlalchemy.ext.asyncio.create_async_engine")
def test_engine_created_with_pool_settings_from_config(mock_create_engine) -> None:
    """create_async_engine is called with pool settings derived from Settings.

    db.py builds TWO engines: the pooled app engine (AsyncAdaptedQueuePool,
    sizing derived from WORKERS: pool_size = max(floor(50/WORKERS), 2),
    max_overflow = max(floor(20/WORKERS), 1)) and a NullPool worker engine.
    """
    _fresh_db_module(_MIN_ENV)

    assert mock_create_engine.call_count == 2
    call_kwargs = mock_create_engine.call_args_list[0].kwargs

    assert call_kwargs["pool_size"] == 50  # max(floor(50 / WORKERS=1), 2)
    assert call_kwargs["max_overflow"] == 20  # max(floor(20 / WORKERS=1), 1)
    assert call_kwargs["pool_recycle"] == 3600
    assert call_kwargs["pool_pre_ping"] is True

    # Second engine is the NullPool worker session engine (no pool sizing args).
    from sqlalchemy import NullPool

    worker_kwargs = mock_create_engine.call_args_list[1].kwargs
    assert worker_kwargs["poolclass"] is NullPool
    assert "pool_size" not in worker_kwargs
    assert "max_overflow" not in worker_kwargs


@patch("sqlalchemy.ext.asyncio.create_async_engine")
def test_engine_created_with_db_url_from_settings(mock_create_engine) -> None:
    """create_async_engine is called with the DB_URL from Settings."""
    _fresh_db_module(_MIN_ENV)

    assert mock_create_engine.call_count >= 1
    call_kwargs = mock_create_engine.call_args_list[0].kwargs

    url = call_kwargs.get("url")
    assert url is not None
    assert isinstance(url, str)
    assert len(url) > 0


@patch("sqlalchemy.ext.asyncio.create_async_engine")
def test_engine_created_with_overridden_pool_settings(mock_create_engine) -> None:
    """create_async_engine derives pool sizing from WORKERS and reads DB_POOL_RECYCLE.

    Triangulation: verifies the db module actually consults Settings rather
    than using hardcoded values — changing WORKERS and DB_POOL_RECYCLE in
    the environment changes the engine's pool arguments.
    """
    env = {**_MIN_ENV, "WORKERS": "5", "DB_POOL_RECYCLE": "7200"}
    _fresh_db_module(env)

    assert mock_create_engine.call_count == 2
    call_kwargs = mock_create_engine.call_args_list[0].kwargs

    assert call_kwargs["pool_size"] == 10  # max(floor(50 / WORKERS=5), 2)
    assert call_kwargs["max_overflow"] == 4  # max(floor(20 / WORKERS=5), 1)
    assert call_kwargs["pool_recycle"] == 7200
