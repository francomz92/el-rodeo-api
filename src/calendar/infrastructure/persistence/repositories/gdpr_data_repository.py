"""Implementación con SQLAlchemy de ICalendarGDPRDataRepository."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.calendar.domain.repositories.gdpr_data_repository_port import (
    ICalendarGDPRDataRepository,
)
from src.calendar.infrastructure.persistence.models import (
    CalendarEvent,
    CalendarEventParticipant,
)


class CalendarGDPRDataRepository(ICalendarGDPRDataRepository):
    """Consultas GDPR de desvinculación y exportación de datos de Calendar.

    Acotadas por usuario y ajenas al tenant: las consultas GDPR actuales filtran
    solo por ``user_id``. Se ejecutan dentro de la transacción de la Unit of Work
    del llamador y nunca hacen commit.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def unlink_user_data(self, user_id: UUID) -> None:
        await self.db.execute(update(CalendarEvent).where(CalendarEvent.user_id == user_id).values(user_id=None))
        await self.db.execute(delete(CalendarEventParticipant).where(CalendarEventParticipant.user_id == user_id))

    async def fetch_schedule_events(self, user_id: UUID) -> list[dict]:
        rows = await self.db.execute(select(CalendarEvent.__table__).where(CalendarEvent.user_id == user_id))
        return [dict(row) for row in rows.mappings().all()]
