"""Implementación con SQLAlchemy de IFinanceGDPRDataRepository."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.finance.domain.repositories.gdpr_data_repository_port import (
    IFinanceGDPRDataRepository,
)
from src.finance.infrastructure.persistence.models import AnimalSupply, Purchase


class FinanceGDPRDataRepository(IFinanceGDPRDataRepository):
    """Consultas GDPR de desvinculación y exportación de datos de Finance.

    Acotadas por usuario y ajenas al tenant: las consultas GDPR actuales filtran
    solo por ``user_id``. Se ejecutan dentro de la transacción de la Unit of Work
    del llamador y nunca hacen commit.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def unlink_user_data(self, user_id: UUID) -> None:
        await self.db.execute(update(Purchase).where(Purchase.user_id == user_id).values(user_id=None))
        await self.db.execute(update(AnimalSupply).where(AnimalSupply.user_id == user_id).values(user_id=None))

    async def fetch_purchases(self, user_id: UUID) -> list[dict]:
        rows = await self.db.execute(select(Purchase.__table__).where(Purchase.user_id == user_id))
        return [dict(row) for row in rows.mappings().all()]

    async def fetch_animal_supplies(self, user_id: UUID) -> list[dict]:
        rows = await self.db.execute(select(AnimalSupply.__table__).where(AnimalSupply.user_id == user_id))
        return [dict(row) for row in rows.mappings().all()]
