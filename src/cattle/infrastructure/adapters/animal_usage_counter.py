"""Contador de uso de animales: cuenta los animales existentes del tenant (S5).

Cuenta en la tabla que es dueña del recurso (``animals``), nunca en
``subscription.metadata``, y usa la sesión de la unit of work del llamador.
"""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.billing.application.ports.resource_usage_counter import IResourceUsageCounter
from src.cattle.domain.constants.animal import AnimalStatus
from src.cattle.infrastructure.persistence.models import Animal


class AnimalUsageCounter(IResourceUsageCounter):
    """Cuenta las filas de ``animals`` de un tenant en la tabla que las posee.

    Los animales ``SOLD`` se excluyen: ``AnimalEntity.can_update`` y
    ``can_delete`` consideran ``SOLD`` como el estado terminal de un animal, así que
    un animal vendido ya no ocupa una plaza en el hato del tenant. ``READY`` y
    ``NOT_READY`` cuentan ambos como animales existentes. No existe una columna de
    borrado lógico en ``Animal`` (los borrados son físicos).
    """

    resource = "animals"

    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def count_for_tenant(self, tenant_id: UUID) -> int:
        statement = select(func.count(Animal.id)).where(
            Animal.tenant_id == tenant_id,
            Animal.status != AnimalStatus.SOLD,
        )
        result = await self.db.execute(statement)
        return int(result.scalar() or 0)
