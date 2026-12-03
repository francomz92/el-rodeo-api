"""Implementación con SQLAlchemy de ICattleGDPRDataRepository."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.cattle.domain.repositories.gdpr_data_repository_port import (
    ICattleGDPRDataRepository,
)
from src.cattle.infrastructure.persistence.models import Animal, AnimalProtocols


class CattleGDPRDataRepository(ICattleGDPRDataRepository):
    """Consultas GDPR de desvinculación y exportación de datos de Cattle.

    Acotadas por usuario y ajenas al tenant: las consultas GDPR actuales filtran
    solo por ``user_id``. Se ejecutan dentro de la transacción de la Unit of Work
    del llamador y nunca hacen commit.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def unlink_user_data(self, user_id: UUID) -> None:
        await self.db.execute(update(Animal).where(Animal.user_id == user_id).values(user_id=None))
        await self.db.execute(update(AnimalProtocols).where(AnimalProtocols.user_id == user_id).values(user_id=None))

    async def fetch_animals(self, user_id: UUID) -> list[dict]:
        rows = await self.db.execute(select(Animal.__table__).where(Animal.user_id == user_id))
        return [dict(row) for row in rows.mappings().all()]

    async def fetch_animal_protocols(self, user_id: UUID) -> list[dict]:
        rows = await self.db.execute(select(AnimalProtocols.__table__).where(AnimalProtocols.user_id == user_id))
        return [dict(row) for row in rows.mappings().all()]
