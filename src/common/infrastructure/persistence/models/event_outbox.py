"""Modelo SQLAlchemy de EventOutbox para el patrón de outbox transaccional.

Los eventos se encolan en memoria durante la ejecución de un use case, se
vuelcan a esta tabla dentro del commit del UoW y después los consume una tarea
periódica de Celery que los reenvía a los subscribers de webhook.
"""

from enum import Enum
from uuid import UUID

from sqlalchemy import Index, Integer, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.common.infrastructure.persistence.models.base import Model


class OutboxStatus(str, Enum):
    """Estados posibles de un evento del outbox."""

    PENDING = "PENDING"
    SENT = "SENT"
    FAILED = "FAILED"


class EventOutbox(Model):
    """Tabla de outbox transaccional para los eventos de dominio.

    Los eventos se insertan aquí durante ``UnitOfWork.commit()`` y los consume
    una tarea de despacho en segundo plano. El índice ``(status, created_at)``
    da soporte a consultas ``get_pending()`` eficientes.
    """

    __tablename__ = "event_outbox"
    __table_args__ = (
        Index(
            "ix_event_outbox_status_created_at",
            "status",
            "created_at",
        ),
    )

    event_id: Mapped[UUID] = mapped_column(
        Uuid,
        nullable=False,
        comment="The domain event's unique identifier (for tracing).",
    )
    event_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Discriminator matching DomainEvent.event_type.",
    )
    aggregate_id: Mapped[UUID] = mapped_column(
        Uuid,
        nullable=False,
        comment="Aggregate that produced the event.",
    )
    payload: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        comment="Serialized event data forwarded to webhook subscribers.",
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=OutboxStatus.PENDING,
        comment="PENDING | SENT | FAILED",
    )
    retry_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="Number of delivery attempts.",
    )
