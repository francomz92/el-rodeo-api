"""User usage counter — counts the tenant's existing users (S5).

Counts on the table that owns the resource (``users``), never on
``subscription.metadata``, and uses the session of the caller's unit of work.
"""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.infrastructure.persistence.models import User
from src.billing.application.ports.resource_usage_counter import IResourceUsageCounter


class UserUsageCounter(IResourceUsageCounter):
    """Counts ``users`` rows of a tenant on the owning table.

    ``is_active == False`` is the domain's soft delete — ``SoftDeleteUserCase``
    sets ``is_active = False`` (and ``tenant_id = NULL``) in one update, so an
    inactive user no longer occupies a seat. ``users.tenant_id`` is nullable
    (identity-level users have no tenant), and the tenant filter naturally
    excludes those rows.
    """

    resource = "users"

    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def count_for_tenant(self, tenant_id: UUID) -> int:
        statement = select(func.count(User.id)).where(
            User.tenant_id == tenant_id,
            User.is_active.is_(True),
        )
        result = await self.db.execute(statement)
        return int(result.scalar() or 0)
