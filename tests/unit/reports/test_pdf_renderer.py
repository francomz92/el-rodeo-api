"""Unit tests for the PDF report pipeline driven by ReportSpec.

Builds the sales summary spec declaratively and renders it through
``PdfExporter``, verifying valid PDF byte structure.
"""

from __future__ import annotations

from datetime import date

from src.reports.application.mappers.sales_summary import (
    build_sales_summary_spec,
)
from src.reports.infrastructure.adapters.export.pdf_exporter import PdfExporter

SALES_DATA = {
    "weekly": [],
    "monthly": [],
    "total": {"revenue": 0, "sales_count": 0, "avg_price_per_kg": 0, "total_weight": 0},
}


class TestGenerateSalesReport:
    """build_sales_summary_spec + PdfExporter produce valid PDF bytes."""

    def test_returns_pdf_bytes(self) -> None:
        """Output starts with PDF magic bytes (%PDF)."""
        spec = build_sales_summary_spec("Test Tenant", date(2026, 1, 1), date(2026, 1, 31), SALES_DATA)

        pdf_bytes = PdfExporter().export(spec)

        assert pdf_bytes.startswith(b"%PDF")
        # PDF header specifies the version
        assert pdf_bytes[1:8] == b"PDF-1.4"
        assert len(pdf_bytes) > 500  # Non-trivial PDF

    def test_empty_data_produces_valid_pdf(self) -> None:
        """Empty report produces a valid PDF (not a 404 or error)."""
        spec = build_sales_summary_spec("Empty Co", date(2025, 1, 1), date(2025, 1, 31), SALES_DATA)

        pdf_bytes = PdfExporter().export(spec)

        assert pdf_bytes.startswith(b"%PDF")
        assert b"%%EOF" in pdf_bytes

    def test_pdf_contains_reportlab_marker(self) -> None:
        """PDF contains the ReportLab generator marker."""
        data = {
            "weekly": [
                {
                    "week_start": "2026-01-06",
                    "revenue": 5000.0,
                    "sales_count": 1,
                    "avg_price_per_kg": 12.5,
                    "total_weight": 400.0,
                }
            ],
            "monthly": [
                {
                    "month_start": "2026-01-01",
                    "revenue": 8000.0,
                    "sales_count": 2,
                    "avg_price_per_kg": 12.31,
                    "total_weight": 650.0,
                }
            ],
            "total": {
                "revenue": 8000.0,
                "sales_count": 2,
                "avg_price_per_kg": 12.31,
                "total_weight": 650.0,
            },
        }
        spec = build_sales_summary_spec("Mi Campo", date(2026, 1, 1), date(2026, 1, 31), data)

        pdf_bytes = PdfExporter().export(spec)

        # Check for ReportLab PDF metadata
        assert b"ReportLab" in pdf_bytes

    def test_pdf_cross_reference_table_present(self) -> None:
        """PDF has a valid xref table and trailer."""
        spec = build_sales_summary_spec("Test", date(2026, 1, 1), date(2026, 1, 31), SALES_DATA)

        pdf_bytes = PdfExporter().export(spec)

        assert b"xref" in pdf_bytes
        assert b"trailer" in pdf_bytes
        assert b"%%EOF" in pdf_bytes
