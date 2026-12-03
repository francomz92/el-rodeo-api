"""Contador de uso de usuarios: cuenta los usuarios existentes del tenant (S5).

Cuenta sobre la tabla que es dueña del recurso (``users``), nunca sobre
``subscription.metadata``, y usa la sesión de la unidad de trabajo del llamador.
"""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.infrastructure.persistence.models import User
from src.billing.application.ports.resource_usage_counter import IResourceUsageCounter


class UserUsageCounter(IResourceUsageCounter):
    """Cuenta las filas de ``users`` de un tenant sobre la tabla dueña del recurso.

    ``is_active == False`` es el soft delete del dominio: ``SoftDeleteUserCase``
    establece ``is_active = False`` (y ``tenant_id = NULL``) en una sola actualización, de modo que un
    usuario inactivo ya no ocupa una plaza. ``users.tenant_id`` es nullable
    (los usuarios de nivel identidad no tienen tenant) y el filtro por tenant excluye
    naturalmente esas filas.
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
