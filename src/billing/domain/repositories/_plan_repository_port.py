from abc import abstractmethod
from uuid import UUID

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.entities.plans import PlanEntity
from src.common.domain.repository import IRepository


class IPlanRepository(IRepository):
    @abstractmethod
    async def get_by_plan_type(self, plan_type: PlanTypeEntity) -> PlanEntity | None:
        """Recupera un plan por su PlanType."""
        raise NotImplementedError

    @abstractmethod
    async def get_by_id(self, id: UUID) -> PlanEntity | None:
        """Recupera un plan por su UUID, o None si no existe."""
        raise NotImplementedError

    @abstractmethod
    async def list_all(self) -> list[PlanEntity]:
        """Lista todos los planes disponibles."""
        raise NotImplementedError
