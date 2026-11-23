"""Animal usage counter — counts the tenant's existing animals (S5).

Counts on the table that owns the resource (``animals``), never on
``subscription.metadata``, and uses the session of the caller's unit of work.
"""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.billing.application.ports.resource_usage_counter import IResourceUsageCounter
from src.cattle.domain.constants.animal import AnimalStatus
from src.cattle.infrastructure.persistence.models import Animal


class AnimalUsageCounter(IResourceUsageCounter):
    """Counts ``animals`` rows of a tenant on the owning table.

    ``SOLD`` animals are excluded: ``AnimalEntity.can_update`` and
    ``can_delete`` treat ``SOLD`` as the terminal status of an animal, so a
    sold animal no longer occupies a slot in the tenant's herd. ``READY`` and
    ``NOT_READY`` both count as existing animals. There is no soft-delete
    column on ``Animal`` (deletes are physical).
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
