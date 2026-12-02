"""Dataclass base DomainEvent.

Todos los eventos de dominio heredan de este dataclass congelado, que aporta
campos comunes: event_id (UUID autogenerado), aggregate_id, event_type,
timestamp (UTC actual) y metadata (dict opcional).
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from src.common.utils.date_utils import get_current_datetime


@dataclass(frozen=True)
class DomainEvent:
    """Clase base para todos los eventos de dominio.

    Atributos:
        event_id:    UUID autogenerado (único por instancia de evento).
        aggregate_id: UUID del agregado que produjo el evento.
        event_type:  Discriminador de tipo cadena (por ejemplo ``"animal.created"``).
        timestamp:   Fecha y hora UTC asignada en el momento de la creación.
        metadata:    Bolsa opcional de clave/valor (por defecto, un dict vacío).
    """

    event_id: UUID = field(default_factory=uuid4)
    aggregate_id: UUID = field(default=UUID(int=0))
    event_type: str = ""
    timestamp: datetime = field(default_factory=get_current_datetime)
    metadata: dict[str, Any] = field(default_factory=dict)
