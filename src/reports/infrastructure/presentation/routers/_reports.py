"""Endpoint REST de report para analítica acotada al tenant.

Tres endpoint de solo lectura bajo ``/reports`` — todos requieren el rol ``ADMIN``:

* ``GET /reports/inventory-summary`` — animales agrupados por estado y tipo
* ``GET /reports/sales-summary`` — ingresos agregados por semana/mes
* ``GET /reports/export/sales-summary`` — los mismos datos como report
  descargable (PDF por defecto, XLSX con ``format=xlsx``)
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response
from fastapi.responses import StreamingResponse

from src.auth.domain.entities._user_role import UserRole
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    GetCurrentUser,
    is_authenticated_current_user,
    require_role,
)
from src.billing.infrastructure.presentation.dependencies.entitlement_dependencies import (
    require_feature,
)
from src.reports.infrastructure.adapters.http.input.report_schemas import (
    SalesSummaryQuery,
)
from src.reports.infrastructure.adapters.http.output.report_schemas import (
    InventorySummaryData,
    ReportWrapper,
    SalesSummaryData,
    TypeBreakdown,
)
from src.reports.infrastructure.presentation.dependencies.reports import (
    GetExportSalesSummaryCase,
    GetInventorySummaryCaseDep,
    GetReportExporter,
    GetSalesSummaryCaseDep,
)

CACHE_TTL = 300

router = APIRouter(
    prefix="/reports",
    tags=["Reports"],
    responses={401: {}, 403: {}},
    dependencies=[
        is_authenticated_current_user,
        require_role(UserRole.ADMIN),
        require_feature("reports.read"),
    ],
)


@router.get("/inventory-summary")
async def inventory_summary(
    current_user: GetCurrentUser,
    inventory_summary_case: GetInventorySummaryCaseDep,
    response: Response,
) -> ReportWrapper[InventorySummaryData]:
    """Devuelve el inventario de animales agrupado por estado y tipo."""
    data = await inventory_summary_case.execute(current_user.tenant_id)
    # response.headers["Cache-Control"] = f"private, max-age={CACHE_TTL}"
    setattr(response.headers, "Cache-Control", f"private, max-age={CACHE_TTL}")

    return ReportWrapper(
        data=InventorySummaryData(
            total=data["total"],
            by_status=data["by_status"],
            by_type=[TypeBreakdown(**t) for t in data["by_type"]],
        ),
        period={"from": None, "to": None},
    )


@router.get("/sales-summary")
async def sales_summary(
    query: Annotated[SalesSummaryQuery, Query()],
    current_user: GetCurrentUser,
    sales_summary_case: GetSalesSummaryCaseDep,
    response: Response,
) -> ReportWrapper[SalesSummaryData]:
    """Devuelve las ventas agregadas por semana y por mes dentro de un rango de fechas."""
    data = await sales_summary_case.execute(current_user.tenant_id, query.from_date, query.to_date)

    # response.headers["Cache-Control"] = f"private, max-age={CACHE_TTL}"
    setattr(response.headers, "Cache-Control", f"private, max-age={CACHE_TTL}")

    return ReportWrapper(
        data=SalesSummaryData(
            weekly=data["weekly"],
            monthly=data["monthly"],
            total=data["total"],
        ),
        period={"from": query.from_date, "to": query.to_date},
    )


@router.get("/export/sales-summary", dependencies=[require_feature("reports.export")])
async def export_sales_summary(
    query: Annotated[SalesSummaryQuery, Query()],
    current_user: GetCurrentUser,
    use_case: GetExportSalesSummaryCase,
    exporter: GetReportExporter,
) -> StreamingResponse:
    """Descarga el report de resumen de ventas (PDF por defecto, XLSX con format=xlsx)."""
    report_bytes = await use_case.execute(current_user.tenant_id, query.from_date, query.to_date)
    filename = f"sales-report-{query.from_date.isoformat()}-{query.to_date.isoformat()}.{exporter.file_extension}"
    return StreamingResponse(
        iter([report_bytes]),
        media_type=exporter.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
