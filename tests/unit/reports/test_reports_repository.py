"""Unit tests for the report aggregation query repositories.

The monolithic ``ReportsRepository`` no longer exists: report SQL now lives in
the context-owned, read-only query repositories that ``ReportsService``
consumes through their ports —
``AnimalInventoryReportQueryRepository`` (cattle) and
``SalesSummaryReportQuery`` (market).

Verifies that each repository returns the expected aggregated shape
(GROUP BY, date_trunc, COALESCE) by inspecting mocked
``AsyncSession.execute`` results.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.cattle.domain.constants.animal import AnimalStatus
from src.cattle.infrastructure.persistence.repositories.inventory_report_query_repository import (
    AnimalInventoryReportQueryRepository,
)
from src.market.infrastructure.persistence.repositories.sales_summary_report_query import (
    SalesSummaryReportQuery,
)

# ── Result/row helpers ────────────────────────────────────────────────────────


def _make_scalar_result(value) -> MagicMock:
    """A result whose .scalar() returns the given value."""
    result = MagicMock()
    result.scalar.return_value = value
    return result


def _make_all_result(rows: list) -> MagicMock:
    """A result whose .all() returns the given rows."""
    result = MagicMock()
    result.all.return_value = rows
    return result


def _make_iter_result(rows: list) -> MagicMock:
    """A result that behaves like a SQLAlchemy sync-iterable Result."""
    result = MagicMock()
    result.__iter__.return_value = iter(rows)
    return result


def _make_one_result(**attrs) -> MagicMock:
    """A result whose .one() returns a row with the given attrs."""
    result = MagicMock()
    result.one.return_value = SimpleNamespace(**attrs)
    return result


def _status_row(status: AnimalStatus, count: int) -> SimpleNamespace:
    return SimpleNamespace(status=status, _mapping={"count": count})


def _type_row(type_name: str, status: AnimalStatus, count: int) -> SimpleNamespace:
    return SimpleNamespace(type_name=type_name, status=status, _mapping={"count": count})


class TestAnimalInventoryReportQueryRepository:
    """get_inventory_summary aggregates animals by status and by type."""

    @pytest.fixture
    def repo(self) -> AnimalInventoryReportQueryRepository:
        session = AsyncMock()
        return AnimalInventoryReportQueryRepository(session=session)

    async def test_returns_correct_keys(self, repo: AnimalInventoryReportQueryRepository) -> None:
        """Result dict has total, by_status, by_type keys with real counts."""
        status_rows = [
            _status_row(AnimalStatus.READY, 2),
            _status_row(AnimalStatus.NOT_READY, 2),
            _status_row(AnimalStatus.SOLD, 1),
        ]
        type_rows = [
            _type_row("Novillo", AnimalStatus.READY, 1),
            _type_row("Novillo", AnimalStatus.SOLD, 1),
        ]

        repo.db.execute = AsyncMock(
            side_effect=[
                _make_scalar_result(5),
                _make_all_result(status_rows),
                _make_all_result(type_rows),
            ]
        )

        result = await repo.get_inventory_summary(tenant_id=uuid4())

        assert set(result) == {"total", "by_status", "by_type"}
        assert result["total"] == 5
        assert result["by_status"] == {"disponible": 2, "no_disponible": 2, "vendido": 1}
        assert result["by_type"] == [
            {"type": "Novillo", "by_status": {"disponible": 1, "no_disponible": 0, "vendido": 1}},
        ]

    async def test_empty_inventory_returns_zeros(
        self,
        repo: AnimalInventoryReportQueryRepository,
    ) -> None:
        """No animals: total=0, every status zeroed, by_type empty."""
        repo.db.execute = AsyncMock(
            side_effect=[
                _make_scalar_result(0),
                _make_all_result([]),
                _make_all_result([]),
            ]
        )

        result = await repo.get_inventory_summary(tenant_id=uuid4())

        assert result["total"] == 0
        assert result["by_status"] == {"disponible": 0, "no_disponible": 0, "vendido": 0}
        assert result["by_type"] == []

    async def test_compiled_query_makes_three_calls(
        self,
        repo: AnimalInventoryReportQueryRepository,
    ) -> None:
        """The inventory summary makes three execute calls."""
        repo.db.execute = AsyncMock(
            side_effect=[
                _make_scalar_result(0),
                _make_all_result([]),
                _make_all_result([]),
            ]
        )

        await repo.get_inventory_summary(tenant_id=uuid4())

        assert repo.db.execute.await_count == 3


class TestSalesSummaryReportQuery:
    """get_sales_summary aggregates sales by week and by month."""

    @pytest.fixture
    def repo(self) -> SalesSummaryReportQuery:
        session = AsyncMock()
        return SalesSummaryReportQuery(session=session)

    async def test_returns_correct_keys(self, repo: SalesSummaryReportQuery) -> None:
        """Result dict has weekly, monthly, total keys."""
        repo.db.execute = AsyncMock(
            side_effect=[
                _make_iter_result([]),
                _make_iter_result([]),
                _make_one_result(revenue=0, sales_count=0, avg_price_per_kg=0, total_weight=0),
            ]
        )

        result = await repo.get_sales_summary(
            tenant_id=uuid4(),
            from_date=date(2026, 1, 1),
            to_date=date(2026, 1, 31),
        )

        assert set(result) == {"weekly", "monthly", "total"}

    async def test_empty_range_returns_zeros(self, repo: SalesSummaryReportQuery) -> None:
        """No sales in range returns empty arrays and zero totals."""
        repo.db.execute = AsyncMock(
            side_effect=[
                _make_iter_result([]),
                _make_iter_result([]),
                _make_one_result(revenue=0, sales_count=0, avg_price_per_kg=0, total_weight=0),
            ]
        )

        result = await repo.get_sales_summary(
            tenant_id=uuid4(),
            from_date=date(2025, 1, 1),
            to_date=date(2025, 1, 31),
        )

        assert result["weekly"] == []
        assert result["monthly"] == []
        assert result["total"]["revenue"] == 0
        assert result["total"]["sales_count"] == 0
        assert result["total"]["avg_price_per_kg"] == 0
        assert result["total"]["total_weight"] == 0

    async def test_weekly_data_parsed_correctly(self, repo: SalesSummaryReportQuery) -> None:
        """Weekly rows parse into the expected dict format."""
        week_row = SimpleNamespace(
            week_start=date(2026, 1, 12),
            revenue=5000.0,
            sales_count=1,
            avg_price_per_kg=12.5,
            total_weight=400.0,
        )

        repo.db.execute = AsyncMock(
            side_effect=[
                _make_iter_result([week_row]),
                _make_iter_result([]),
                _make_one_result(revenue=5000, sales_count=1, avg_price_per_kg=12.5, total_weight=400.0),
            ]
        )

        result = await repo.get_sales_summary(
            tenant_id=uuid4(),
            from_date=date(2026, 1, 1),
            to_date=date(2026, 1, 31),
        )

        assert len(result["weekly"]) == 1
        week = result["weekly"][0]
        assert week["week_start"] == "2026-01-12"
        assert week["revenue"] == 5000.0
        assert week["sales_count"] == 1
        assert week["avg_price_per_kg"] == 12.5
        assert week["total_weight"] == 400.0
        assert result["monthly"] == []
