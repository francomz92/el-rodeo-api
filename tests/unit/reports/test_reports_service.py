"""Unit tests for ReportsService — cache-aside pattern and key format.

Verifies that the service delegates to the repository and cache correctly,
and that cache keys follow the ``reports:{tenant_id}:{report_name}`` format.
"""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.reports.application.services.reports_service import ReportsService


@pytest.fixture
def mock_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def mock_cache() -> AsyncMock:
    cache = AsyncMock()

    async def _get_or_set(key: str, ttl: int, factory):
        return await factory()

    cache.get_or_set = AsyncMock(side_effect=_get_or_set)
    return cache


@pytest.fixture
def service(mock_cache: AsyncMock) -> ReportsService:
    # ReportsService takes only the cache; the repository is passed per call.
    return ReportsService(cache=mock_cache)


class TestReportsServiceCacheKeys:
    """Cache key format follows the ``reports:{tid}:{name}`` pattern."""

    async def test_inventory_cache_key_format(
        self,
        service: ReportsService,
        mock_repo: AsyncMock,
        mock_cache: AsyncMock,
    ) -> None:
        """Inventory uses key ``reports:{tid}:inventory``."""
        tid = uuid4()
        mock_repo.get_inventory_summary = AsyncMock(return_value={"total": 0})

        await service.get_inventory_summary(tid, mock_repo)

        call_key = mock_cache.get_or_set.call_args[1]["key"]
        assert call_key == f"reports:{tid}:inventory"

    async def test_sales_cache_key_format(
        self,
        service: ReportsService,
        mock_repo: AsyncMock,
        mock_cache: AsyncMock,
    ) -> None:
        """Sales uses key ``reports:{tid}:sales:{from}:{to}``."""
        tid = uuid4()
        from_date = date(2026, 1, 1)
        to_date = date(2026, 1, 31)
        mock_repo.get_sales_summary = AsyncMock(
            return_value={"weekly": [], "monthly": [], "total": {}},
        )

        await service.get_sales_summary(tid, from_date, to_date, mock_repo)

        call_key = mock_cache.get_or_set.call_args[1]["key"]
        assert call_key == f"reports:{tid}:sales:2026-01-01:2026-01-31"

    async def test_sales_cache_ttl_is_300(
        self,
        service: ReportsService,
        mock_repo: AsyncMock,
        mock_cache: AsyncMock,
    ) -> None:
        """Cache TTL must be 300 seconds."""
        tid = uuid4()
        mock_repo.get_inventory_summary = AsyncMock(return_value={"total": 0})

        await service.get_inventory_summary(tid, mock_repo)

        call_ttl = mock_cache.get_or_set.call_args[1]["ttl"]
        assert call_ttl == 300


class TestReportsServiceDelegation:
    """Service delegates to repository and uses get_or_set."""

    async def test_get_inventory_summary_delegates_to_repo(
        self,
        service: ReportsService,
        mock_repo: AsyncMock,
    ) -> None:
        """get_inventory_summary calls repo.get_inventory_summary."""
        tid = uuid4()
        expected = {"total": 5, "by_status": {}, "by_type": []}
        mock_repo.get_inventory_summary = AsyncMock(return_value=expected)

        result = await service.get_inventory_summary(tid, mock_repo)

        assert result == expected
        mock_repo.get_inventory_summary.assert_awaited_once_with(tenant_id=tid)

    async def test_get_sales_summary_delegates_to_repo(
        self,
        service: ReportsService,
        mock_repo: AsyncMock,
    ) -> None:
        """get_sales_summary calls repo.get_sales_summary with correct args."""
        tid = uuid4()
        from_date = date(2026, 1, 1)
        to_date = date(2026, 1, 31)
        expected = {"weekly": [], "monthly": [], "total": {}}
        mock_repo.get_sales_summary = AsyncMock(return_value=expected)

        result = await service.get_sales_summary(tid, from_date, to_date, mock_repo)

        assert result == expected
        mock_repo.get_sales_summary.assert_awaited_once_with(
            tenant_id=tid,
            from_date=from_date,
            to_date=to_date,
        )

    async def test_cache_hit_does_not_call_repo(
        self,
        mock_cache: AsyncMock,
    ) -> None:
        """When get_or_set returns cached data, the factory (repo) is NOT called."""
        mock_repo = AsyncMock()
        cached_data = {"total": 42}

        mock_cache.get_or_set = AsyncMock(return_value=cached_data)

        svc = ReportsService(cache=mock_cache)
        result = await svc.get_inventory_summary(uuid4(), mock_repo)

        assert result == cached_data
        mock_repo.get_inventory_summary.assert_not_called()
