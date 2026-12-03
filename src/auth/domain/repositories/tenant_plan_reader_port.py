from abc import abstractmethod
from uuid import UUID

from src.billing.domain.entities import PlanEntity
from src.common.domain.repository import IRepository


class ITenantPlanReader(IRepository):
    """Vista de solo lectura del plan actual del tenant.

    La suscripción de billing es la única fuente de verdad sobre el plan
    que tiene un tenant; la columna ``plan_id`` de la fila del tenant no
    se mantiene. Auth consume este puerto en lugar de consultar las
    tablas de billing directamente.
    """

    @abstractmethod
    async def get_current_plan_for_tenant(self, tenant_id: UUID) -> PlanEntity | None:
        """Resuelve el plan detrás de la suscripción actual del tenant.

        Devuelve None cuando el tenant todavía no tiene una fila de suscripción.
        """
        raise NotImplementedError
