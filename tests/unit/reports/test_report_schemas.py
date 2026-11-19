"""Unit tests for report input/output Pydantic schemas.

Covers ``SalesSummaryQuery`` date-range validation (max 365 days) and
``ReportWrapper``, ``InventorySummaryData``, ``SalesSummaryData`` structure.
"""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from src.reports.infrastructure.adapters.http.input.report_schemas import (
    SalesSummaryQuery,
)
from src.reports.infrastructure.adapters.http.output.report_schemas import (
    InventorySummaryData,
    ReportWrapper,
    SalesSummaryData,
    TypeBreakdown,
)


class TestSalesSummaryQueryValidator:
    """SalesSummaryQuery must enforce the 365-day range limit."""

    def test_happy_path_valid_range(self) -> None:
        """A range of exactly 365 days passes validation."""
        query = SalesSummaryQuery(
            from_date=date(2026, 1, 1),
            to_date=date(2026, 12, 31),
        )
        assert query.from_date == date(2026, 1, 1)
        assert query.to_date == date(2026, 12, 31)

    def test_same_date_accepted(self) -> None:
        """from_date == to_date (0 days) is valid."""
        query = SalesSummaryQuery(
            from_date=date(2026, 6, 15),
            to_date=date(2026, 6, 15),
        )
        assert query.to_date == query.from_date

    def test_boundary_365_days_accepted(self) -> None:
        """Exactly 365 days difference is valid."""
        query = SalesSummaryQuery(
            from_date=date(2024, 1, 1),
            to_date=date(2024, 12, 31),
        )
        diff = (query.to_date - query.from_date).days
        assert diff == 365

    def test_exceeds_365_days_raises_validation_error(self) -> None:
        """Range of 366 days raises a ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            SalesSummaryQuery(
                from_date=date(2024, 1, 1),
                to_date=date(2025, 1, 1),
            )
        errors = exc_info.value.errors()
        # The error should reference the to_date field
        assert any("to_date" in e["loc"] for e in errors)
        assert any("365" in str(e["msg"]) for e in errors)

    def test_large_range_rejected(self) -> None:
        """A 2-year range is rejected."""
        with pytest.raises(ValidationError):
            SalesSummaryQuery(
                from_date=date(2024, 1, 1),
                to_date=date(2026, 7, 23),
            )


class TestInventorySummaryData:
    """InventorySummaryData structure and defaults."""

    def test_defaults_are_zero_and_empty(self) -> None:
        """Empty InventorySummaryData has total=0, by_status={}, by_type=[]."""
        data = InventorySummaryData()
        assert data.total == 0
        assert data.by_status == {}
        assert data.by_type == []

    def test_with_data(self) -> None:
        """InventorySummaryData accepts a populated structure."""
        data = InventorySummaryData(
            total=5,
            by_status={"disponible": 2, "no_disponible": 2, "vendido": 1},
            by_type=[
                TypeBreakdown(type="Novillo", by_status={"disponible": 1, "vendido": 1}),
            ],
        )
        assert data.total == 5
        assert data.by_status["disponible"] == 2
        assert data.by_type[0].type == "Novillo"
        assert data.by_type[0].by_status["disponible"] == 1


class TestSalesSummaryData:
    """SalesSummaryData structure and defaults."""

    def test_defaults_are_empty_and_zero(self) -> None:
        """Empty SalesSummaryData has empty lists and zero totals."""
        data = SalesSummaryData()
        assert data.weekly == []
        assert data.monthly == []
        assert data.total.revenue == 0.0
        assert data.total.sales_count == 0

    def test_with_data(self) -> None:
        """SalesSummaryData accepts populated weekly/monthly/total."""
        data = SalesSummaryData(
            weekly=[{"week_start": "2026-01-06", "revenue": 5000.0, "sales_count": 1, "avg_price_per_kg": 12.5, "total_weight": 400.0}],
            monthly=[{"month_start": "2026-01-01", "revenue": 8000.0, "sales_count": 2, "avg_price_per_kg": 12.31, "total_weight": 650.0}],
            total={"revenue": 8000.0, "sales_count": 2, "avg_price_per_kg": 12.31, "total_weight": 650.0},
        )
        assert len(data.weekly) == 1
        assert data.weekly[0].revenue == 5000.0
        assert len(data.monthly) == 1
        assert data.monthly[0].revenue == 8000.0
        assert data.total.revenue == 8000.0
        assert data.total.sales_count == 2
        assert data.total.total_weight == 650.0


class TestReportWrapper:
    """ReportWrapper generic envelope."""

    def test_wrapper_has_required_fields(self) -> None:
        """ReportWrapper contains data, generated_at, period."""
        wrapper = ReportWrapper(data={"total": 5})
        assert wrapper.data == {"total": 5}
        assert wrapper.generated_at is not None
        assert wrapper.period == {}

    def test_period_with_dates(self) -> None:
        """Period dict can carry from/to date strings."""
        wrapper = ReportWrapper(
            data={"total": 0},
            period={"from": "2026-01-01", "to": "2026-01-31"},
        )
        assert wrapper.period["from"] == "2026-01-01"
        assert wrapper.period["to"] == "2026-01-31"
