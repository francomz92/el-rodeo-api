"""End-to-end wiring of the plan gate on the reports router (T5 / S1 S2 S8).

``reports`` is the only module whose read key does not cover every endpoint:
the router carries ``reports.read`` for the JSON summaries, while the
download endpoint additionally carries ``reports.export``. PRO grants the
former and ENTERPRISE is required for the latter.
"""

import pytest
from httpx import AsyncClient

from src.billing.domain.constants.plans import PlanTypeEntity
from tests.integration.billing.entitlements_seed import seed_tenant_entitlements

pytestmark = [pytest.mark.asyncio]

SUMMARY_PATH = "/reports/sales-summary"
EXPORT_PATH = "/reports/export/sales-summary"
RANGE = {"from_date": "2026-01-01", "to_date": "2026-01-31"}


class TestReportsExportGate:
    """Router-level ``reports.read`` plus endpoint-level ``reports.export``."""

    async def test_pro_plan_reads_the_json_summary(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """S1: PRO grants reports.read, so the JSON summary is served."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)

        response = await client.get(SUMMARY_PATH, params=RANGE)

        assert response.status_code == 200, response.text
        assert "data" in response.json()

    async def test_pro_plan_cannot_download_the_report(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """S1/S2: reports.export is ENTERPRISE-only, so PRO is asked to upgrade."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)

        response = await client.get(EXPORT_PATH, params=RANGE)

        assert response.status_code == 403
        body = response.json()
        assert body["success"] is False
        assert body["error"]["code"] == "plan_required_error"
        assert body["error"]["message"] == "Esta funcionalidad requiere el plan ENTERPRISE"
        assert body["error"]["details"] == [
            {"field": "plan_type", "message": "actual: pro, requerido: enterprise"},
        ]

    async def test_enterprise_plan_downloads_the_report(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """S1: ENTERPRISE grants reports.export, so the stream is served."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.ENTERPRISE)

        response = await client.get(EXPORT_PATH, params=RANGE)

        assert response.status_code == 200, response.text
        assert response.headers.get("content-type") == "application/pdf"
        assert "attachment" in response.headers.get("content-disposition", "")

    async def test_free_plan_cannot_reach_reports_at_all(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """S1/S9: FREE grants no reports key, so both endpoints deny."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.FREE)

        summary = await client.get(SUMMARY_PATH, params=RANGE)
        export = await client.get(EXPORT_PATH, params=RANGE)

        assert summary.status_code == 403
        assert summary.json()["error"]["code"] == "plan_required_error"
        assert export.status_code == 403
        assert export.json()["error"]["code"] == "plan_required_error"
