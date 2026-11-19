"""Unit tests for ExportSalesSummaryUseCase — ReportSpec building.

The use case collects the sales data dict, builds a declarative ReportSpec
and hands it to the IReportExporter port. A capturing fake exporter pins
the spec shape without any real renderer.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID, uuid4

import pytest

from src.common.domain.exceptions import NotFoundError
from src.reports.application.dto.report_spec import ReportSpec
from src.reports.application.services.reports_service import ReportsService
from src.reports.application.uses_cases.report_cases.export_sales_summary_case import (
    ExportSalesSummaryCase,
)


class _FakeRepo:
    async def get_sales_summary(self, *, tenant_id: UUID, from_date: date, to_date: date) -> dict[str, Any]:
        return {
            "weekly": [
                {
                    "week_start": "2026-01-06",
                    "revenue": 5000.5,
                    "sales_count": 3,
                    "avg_price_per_kg": 12.5,
                    "total_weight": 400.0,
                }
            ],
            "monthly": [],
            "total": {
                "revenue": 5000.5,
                "sales_count": 3,
                "avg_price_per_kg": 12.5,
                "total_weight": 400.0,
            },
        }


class _FakeCache:
    async def get_or_set(self, *, key: str, ttl: int, factory) -> Any:
        return await factory()


class _FakeUoW:
    def __init__(self, repo: _FakeRepo) -> None:
        self._repo = repo

    async def __aenter__(self) -> "_FakeUoW":
        return self

    async def __aexit__(self, *exc: object) -> bool:
        return False

    def get_repository(self, port: type) -> _FakeRepo:
        return self._repo


class _CapturingExporter:
    def __init__(self) -> None:
        self.captured: ReportSpec | None = None

    def export(self, spec: ReportSpec) -> bytes:
        self.captured = spec
        return b"FAKE-BYTES"


def _build_case(exporter: _CapturingExporter) -> ExportSalesSummaryCase:
    return ExportSalesSummaryCase(
        _FakeUoW(_FakeRepo()),
        ReportsService(_FakeCache()),
        exporter,
    )


SALES_DATA = {
    "weekly": [
        {
            "week_start": "2026-01-06",
            "revenue": 5000.5,
            "sales_count": 3,
            "avg_price_per_kg": 12.5,
            "total_weight": 400.0,
        }
    ],
    "monthly": [],
    "total": {
        "revenue": 5000.5,
        "sales_count": 3,
        "avg_price_per_kg": 12.5,
        "total_weight": 400.0,
    },
}


class TestExportSalesSummaryUseCase:
    @pytest.mark.asyncio
    async def test_hands_spec_to_exporter_and_returns_its_bytes(self) -> None:
        exporter = _CapturingExporter()
        case = _build_case(exporter)

        out = await case.execute(uuid4(), date(2026, 1, 1), date(2026, 1, 31))

        assert out == b"FAKE-BYTES"
        assert exporter.captured is not None

    @pytest.mark.asyncio
    async def test_spec_contains_sales_sections(self) -> None:
        exporter = _CapturingExporter()
        case = _build_case(exporter)

        await case.execute(uuid4(), date(2026, 1, 1), date(2026, 1, 31))

        spec = exporter.captured
        assert spec is not None
        assert "Reporte de Ventas" in spec.title
        assert "2026-01-01" in (spec.period_text or "")
        section_titles = {s.title for s in spec.sections}
        assert {"Resumen Semanal", "Resumen Mensual", "Totales"} <= section_titles

    @pytest.mark.asyncio
    async def test_spec_rows_use_existing_data_shape(self) -> None:
        """Weekly rows are formatted from the ReportsService data dict."""
        exporter = _CapturingExporter()
        case = _build_case(exporter)

        await case.execute(uuid4(), date(2026, 1, 1), date(2026, 1, 31))

        spec = exporter.captured
        assert spec is not None
        weekly = next(s for s in spec.sections if s.title == "Resumen Semanal")
        assert weekly.headers == [
            "Semana",
            "Ingresos",
            "Ventas",
            "Precio Prom./Kg",
            "Peso Total",
        ]
        assert weekly.rows == [["2026-01-06", "$5,000.50", "3", "$12.50", "400.0 kg"]]

    @pytest.mark.asyncio
    async def test_none_tenant_raises_not_found(self) -> None:
        case = _build_case(_CapturingExporter())

        with pytest.raises(NotFoundError):
            await case.execute(None, date(2026, 1, 1), date(2026, 1, 31))
