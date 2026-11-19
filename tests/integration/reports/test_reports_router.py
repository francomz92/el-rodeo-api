"""Integration tests for report endpoints.

Tests against a real test database with full stack:
  router → service → repository → SQLAlchemy → asyncpg

Fixtures from ``tests/integration/conftest.py`` provide:
  - ``client`` (ADMIN-level user)
  - ``admin_role_client`` (ADMIN-role user)
  - ``editor_client`` (EDITOR-role user)
  - ``viewer_client`` (VIEWER-role user)
  - ``test_tenant_id`` (tenant UUID for seed data)
  - ``test_animal_type_id`` (animal type UUID)
"""

from typing import Any

import pytest
from httpx import AsyncClient

# ── Helpers ─────────────────────────────────────────────────────────────


def _assert_report_wrapper(body: dict[str, Any]) -> None:
    """Assert the standard report response envelope."""
    assert "data" in body
    assert "generated_at" in body
    assert "period" in body


# ── Inventory Summary ───────────────────────────────────────────────────


@pytest.mark.asyncio
class TestInventorySummary:
    """GET /reports/inventory-summary."""

    INVENTORY_PATH = "/reports/inventory-summary"

    async def test_empty_inventory_returns_zeros(
        self,
        client: AsyncClient,
    ) -> None:
        """No animals returns total=0 and zero status counts."""
        response = await client.get(self.INVENTORY_PATH)

        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        body = response.json()
        _assert_report_wrapper(body)
        data = body["data"]
        assert data["total"] == 0
        assert data["by_status"]["disponible"] == 0
        assert data["by_status"]["no_disponible"] == 0
        assert data["by_status"]["vendido"] == 0
        assert data["by_type"] == []

    async def test_non_admin_returns_403(
        self,
        viewer_client: AsyncClient,
    ) -> None:
        """VIEWER role gets 403 Forbidden."""
        response = await viewer_client.get(self.INVENTORY_PATH)
        assert response.status_code == 403

    async def test_editor_returns_403(
        self,
        editor_client: AsyncClient,
    ) -> None:
        """EDITOR role gets 403 Forbidden."""
        response = await editor_client.get(self.INVENTORY_PATH)
        assert response.status_code == 403

    async def test_admin_role_can_access(
        self,
        admin_role_client: AsyncClient,
    ) -> None:
        """ADMIN role user succeeds."""
        response = await admin_role_client.get(self.INVENTORY_PATH)
        assert response.status_code == 200


# ── Sales Summary ──────────────────────────────────────────────────────


@pytest.mark.asyncio
class TestSalesSummary:
    """GET /reports/sales-summary."""

    SALES_PATH = "/reports/sales-summary"

    async def test_empty_range_returns_zero_aggregation(
        self,
        client: AsyncClient,
    ) -> None:
        """No sales in date range returns zero aggregations."""
        response = await client.get(
            self.SALES_PATH,
            params={"from_date": "2025-01-01", "to_date": "2025-01-31"},
        )

        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        body = response.json()
        _assert_report_wrapper(body)
        data = body["data"]
        assert data["weekly"] == []
        assert data["monthly"] == []
        assert data["total"]["revenue"] == 0
        assert data["total"]["sales_count"] == 0
        assert data["total"]["total_weight"] == 0

    async def test_exceeds_365_days_returns_422(
        self,
        client: AsyncClient,
    ) -> None:
        """Range exceeding 365 days returns 422."""
        response = await client.get(
            self.SALES_PATH,
            params={"from_date": "2024-01-01", "to_date": "2026-07-23"},
        )
        assert response.status_code == 422

    async def test_non_admin_returns_403(
        self,
        viewer_client: AsyncClient,
    ) -> None:
        """VIEWER gets 403 Forbidden."""
        response = await viewer_client.get(
            self.SALES_PATH,
            params={"from_date": "2026-01-01", "to_date": "2026-01-31"},
        )
        assert response.status_code == 403

    async def test_missing_query_params_returns_422(
        self,
        client: AsyncClient,
    ) -> None:
        """Missing from_date/to_date returns 422."""
        response = await client.get(self.SALES_PATH)
        assert response.status_code == 422

    async def test_admin_role_can_access(
        self,
        admin_role_client: AsyncClient,
    ) -> None:
        """ADMIN role user can access sales summary."""
        response = await admin_role_client.get(
            self.SALES_PATH,
            params={"from_date": "2026-01-01", "to_date": "2026-01-31"},
        )
        assert response.status_code == 200


# ── Sales Export (PDF) ──────────────────────────────────────────────────


@pytest.mark.asyncio
class TestSalesExport:
    """GET /reports/export/sales-summary."""

    EXPORT_PATH = "/reports/export/sales-summary"

    async def test_empty_range_returns_valid_pdf(
        self,
        client: AsyncClient,
    ) -> None:
        """No sales data produces a valid PDF (not a 404)."""
        response = await client.get(
            self.EXPORT_PATH,
            params={"from_date": "2025-01-01", "to_date": "2025-01-31"},
        )

        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        assert response.headers.get("content-type") == "application/pdf"
        assert "attachment" in response.headers.get("content-disposition", "")
        assert response.content.startswith(b"%PDF")

    async def test_export_returns_pdf_content_type(
        self,
        client: AsyncClient,
    ) -> None:
        """PDF export returns application/pdf content type."""
        response = await client.get(
            self.EXPORT_PATH,
            params={"from_date": "2026-01-01", "to_date": "2026-01-31"},
        )
        assert response.status_code == 200
        assert response.headers.get("content-type") == "application/pdf"

    async def test_export_has_content_disposition(
        self,
        client: AsyncClient,
    ) -> None:
        """Response has Content-Disposition: attachment with filename."""
        response = await client.get(
            self.EXPORT_PATH,
            params={"from_date": "2026-01-01", "to_date": "2026-01-31"},
        )
        cd = response.headers.get("content-disposition", "")
        assert "attachment" in cd
        assert "filename=" in cd

    async def test_non_admin_returns_403(
        self,
        viewer_client: AsyncClient,
    ) -> None:
        """VIEWER gets 403 Forbidden on export."""
        response = await viewer_client.get(
            self.EXPORT_PATH,
            params={"from_date": "2026-01-01", "to_date": "2026-01-31"},
        )
        assert response.status_code == 403

    async def test_admin_role_can_access(
        self,
        admin_role_client: AsyncClient,
    ) -> None:
        """ADMIN-role user can access export."""
        response = await admin_role_client.get(
            self.EXPORT_PATH,
            params={"from_date": "2026-01-01", "to_date": "2026-01-31"},
        )
        assert response.status_code == 200

    async def test_format_xlsx_returns_spreadsheet(
        self,
        client: AsyncClient,
    ) -> None:
        """format=xlsx returns an XLSX workbook with the spreadsheet mime type."""
        response = await client.get(
            self.EXPORT_PATH,
            params={
                "from_date": "2026-01-01",
                "to_date": "2026-01-31",
                "format": "xlsx",
            },
        )

        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        assert response.headers.get("content-type") == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        assert response.content.startswith(b"PK\x03\x04")
        cd = response.headers.get("content-disposition", "")
        assert ".xlsx" in cd

    async def test_format_pdf_explicit_returns_pdf(
        self,
        client: AsyncClient,
    ) -> None:
        """format=pdf explicitly returns the same PDF contract as the default."""
        response = await client.get(
            self.EXPORT_PATH,
            params={
                "from_date": "2026-01-01",
                "to_date": "2026-01-31",
                "format": "pdf",
            },
        )

        assert response.status_code == 200
        assert response.headers.get("content-type") == "application/pdf"
        assert response.content.startswith(b"%PDF")

    async def test_invalid_format_returns_422(
        self,
        client: AsyncClient,
    ) -> None:
        """Unknown format values are rejected with 422."""
        response = await client.get(
            self.EXPORT_PATH,
            params={
                "from_date": "2026-01-01",
                "to_date": "2026-01-31",
                "format": "csv",
            },
        )
        assert response.status_code == 422
