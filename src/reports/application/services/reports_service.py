"""Servicio de aplicación para la generación de report con cache-aside.

Usa los puertos de consulta de report para el acceso a datos e ``ICacheService``
para el cacheo read-through. No se necesita Unit of Work — los report son de
solo lectura.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from src.cattle.domain.repositories.inventory_report_query_port import (
    IAnimalInventoryReportQuery,
)
from src.common.domain.ports.cache_service import ICacheService
from src.market.domain.repositories.sales_summary_report_query_port import (
    ISalesSummaryReportQuery,
)


class ReportsService:
    """Orquesta la generación de report con el patrón cache-aside.

    Las consultas de inventario y ventas se delegan a los puertos de repository
    que las poseen. Los resultados se cachean mediante ``ICacheService`` con un
    TTL de 5 minutos. Las claves de cache siguen el patrón
    ``reports:{tenant_id}:{report_name}[:args]``.
    """

    CACHE_TTL = 300  # 5 minutos
    CACHE_PREFIX = "reports"

    def __init__(self, cache: ICacheService) -> None:
        self._cache = cache

    def _cache_key(self, tenant_id: UUID, report: str, *args: str) -> str:
        parts = [self.CACHE_PREFIX, str(tenant_id), report, *args]
        return ":".join(parts)

    async def get_inventory_summary(self, tenant_id: UUID, repository: IAnimalInventoryReportQuery) -> dict:
        """Devuelve el resumen de inventario desde el cache o recién calculado."""
        key = self._cache_key(tenant_id, "inventory")
        return await self._cache.get_or_set(
            key=key,
            ttl=self.CACHE_TTL,
            factory=lambda: repository.get_inventory_summary(tenant_id=tenant_id),
        )

    async def get_sales_summary(
        self,
        tenant_id: UUID,
        from_date: date,
        to_date: date,
        repository: ISalesSummaryReportQuery,
    ) -> dict:
        """Devuelve el resumen de ventas desde el cache o recién calculado para un rango de fechas."""
        key = self._cache_key(
            tenant_id,
            "sales",
            from_date.isoformat(),
            to_date.isoformat(),
        )
        return await self._cache.get_or_set(
            key=key,
            ttl=self.CACHE_TTL,
            factory=lambda: repository.get_sales_summary(
                tenant_id=tenant_id,
                from_date=from_date,
                to_date=to_date,
            ),
        )
