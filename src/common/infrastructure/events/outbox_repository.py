"""Repository para las operaciones sobre la tabla de outbox transaccional.

Proporciona métodos tipo CRUD sobre la tabla ``event_outbox`` que usa el
despachador del outbox para obtener los eventos pendientes y actualizar su
estado.
"""

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.infrastructure.persistence.models.event_outbox import (
    EventOutbox,
    OutboxStatus,
)

_MAX_RETRIES = 5


class OutboxRepository:
    """Repository para las operaciones sobre la tabla de outbox transaccional.

    Envuelve una ``AsyncSession`` y proporciona consultas y mutaciones
    acotadas sobre la tabla ``event_outbox``. NO gestiona transacciones: quien
    invoca es responsable del commit/rollback.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def add(self, event_outbox: EventOutbox) -> None:
        """Encola *event_outbox* para su inserción durante el siguiente commit."""
        self.db.add(event_outbox)

    async def get_pending(self, limit: int = 100) -> list[EventOutbox]:
        """Devuelve hasta *limit* eventos listos para su entrega.

        Incluye los eventos PENDING y los eventos FAILED que todavía tienen
        reintentos disponibles. Los eventos se devuelven del más antiguo al más
        reciente.
        """
        stmt = (
            select(EventOutbox)
            .where(
                or_(
                    EventOutbox.status == OutboxStatus.PENDING,
                    (EventOutbox.status == OutboxStatus.FAILED) & (EventOutbox.retry_count < _MAX_RETRIES),
                )
            )
            .order_by(EventOutbox.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def mark_sent(self, event_outbox: EventOutbox) -> None:
        """Marca *event_outbox* como reenviado correctamente."""
        event_outbox.status = OutboxStatus.SENT

    async def mark_failed(self, event_outbox: EventOutbox) -> None:
        """Marca *event_outbox* como fallido de forma permanente."""
        event_outbox.status = OutboxStatus.FAILED
