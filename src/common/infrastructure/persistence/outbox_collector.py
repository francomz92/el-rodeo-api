"""Recolecta y persiste los eventos de dominio dentro de la transacción activa de la base de datos."""

import dataclasses
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.common.domain.events.base import DomainEvent
from src.common.infrastructure.persistence.models.event_outbox import EventOutbox


def serialize_event(event: DomainEvent) -> dict:
    """Serializa un evento de dominio a un dict seguro para JSON, incluyendo los campos de las subclases."""
    raw = dataclasses.asdict(event)
    return {key: str(value) if isinstance(value, (UUID, datetime)) else value for key, value in raw.items()}


class OutboxCollector:
    """Gestiona los eventos de dominio en cola y los serializa para la sesión activa."""

    def __init__(self) -> None:
        self.events: list[DomainEvent] = []

    def add_event(self, event: DomainEvent) -> None:
        """Añade *event* a la cola FIFO sin copiarlo."""
        self.events.append(event)

    def flush(self, session: AsyncSession) -> None:
        """Serializa los eventos en cola y añade las filas a la transacción activa."""
        for event in self.events:
            session.add(
                EventOutbox(
                    event_id=event.event_id,
                    event_type=event.event_type,
                    aggregate_id=event.aggregate_id,
                    payload=serialize_event(event),
                )
            )
        self.clear()

    def clear(self) -> None:
        """Vacía la cola existente en el mismo objeto."""
        self.events.clear()
