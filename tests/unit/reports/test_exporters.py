"""Unit tests for spec-driven report exporters (PDF and XLSX).

Exports are driven by a declarative ``ReportSpec``: the application layer
builds the layout, and each exporter renders the exact same spec into its
own byte format. Tests pin the magic bytes so regressions surface early.
"""

from __future__ import annotations

import io
import zipfile

from src.reports.application.dto.report_spec import (
    ReportSpec,
    TableSection,
    TotalsSection,
)
from src.reports.infrastructure.adapters.export.pdf_exporter import PdfExporter
from src.reports.infrastructure.adapters.export.xlsx_exporter import XlsxExporter


def _sales_spec() -> ReportSpec:
    return ReportSpec(
        title="Reporte de Ventas — Test Tenant",
        period_text="Período: 2026-01-01 — 2026-01-31",
        sections=[
            TableSection(
                title="Resumen Semanal",
                headers=["Semana", "Ingresos", "Ventas"],
                rows=[["2026-01-06", "$5,000.50", "3"]],
                empty_message="No hay datos semanales para el período seleccionado.",
            ),
            TableSection(
                title="Resumen Mensual",
                headers=["Mes", "Ingresos", "Ventas"],
                rows=[],
                empty_message="No hay datos mensuales para el período seleccionado.",
            ),
            TotalsSection(
                title="Totales",
                rows=[
                    ["Ingresos Totales", "$8,000.00"],
                    ["Cantidad de Ventas", "5"],
                ],
            ),
        ],
    )


class TestPdfExporter:
    """PdfExporter renders a valid PDF document from a ReportSpec."""

    def test_returns_pdf_bytes(self) -> None:
        out = PdfExporter().export(_sales_spec())

        assert out.startswith(b"%PDF")
        assert b"%%EOF" in out
        assert len(out) > 500  # Non-trivial PDF

    def test_reportlab_marker_present(self) -> None:
        out = PdfExporter().export(_sales_spec())
        assert b"ReportLab" in out

    def test_empty_table_section_produces_valid_pdf(self) -> None:
        spec = ReportSpec(
            title="T",
            period_text=None,
            sections=[
                TableSection(title="S", headers=["A"], rows=[], empty_message="Vacío."),
            ],
        )
        out = PdfExporter().export(spec)

        assert out.startswith(b"%PDF")


class TestXlsxExporter:
    """XlsxExporter renders a valid XLSX workbook from the same ReportSpec."""

    def test_returns_xlsx_bytes(self) -> None:
        out = XlsxExporter().export(_sales_spec())

        assert out.startswith(b"PK\x03\x04")

    def test_xlsx_is_a_valid_zip_with_worksheet(self) -> None:
        out = XlsxExporter().export(_sales_spec())

        with zipfile.ZipFile(io.BytesIO(out)) as zf:
            names = zf.namelist()
            assert any(name.endswith("sheet1.xml") for name in names)

    def test_xlsx_content_and_pdf_from_same_spec(self) -> None:
        """Both exporters accept the identical spec without spec-specific APIs."""
        spec = _sales_spec()

        pdf_out = PdfExporter().export(spec)
        xlsx_out = XlsxExporter().export(spec)

        assert pdf_out.startswith(b"%PDF")
        assert xlsx_out.startswith(b"PK\x03\x04")
