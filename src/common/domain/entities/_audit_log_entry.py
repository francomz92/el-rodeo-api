from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from src.common.utils.date_utils import get_current_datetime


@dataclass(frozen=True)
class AuditLogEntry:
    """Entrada inmutable del registro de auditoría que representa una única operación CUD.

    Se crea antes del commit en la base de datos y se persiste en la misma
    transacción mediante el mecanismo de cola y flush de AuditRepository. Los
    campos se corresponden 1:1 con las columnas de la tabla audit_log.
    """

    id: UUID
    entity_id: UUID
    tenant_id: UUID | None = None
    user_id: UUID | None = None
    action: str = ""
    entity_type: str = ""
    old_values: dict | None = None
    new_values: dict | None = None
    ip_address: str | None = None
    metadata: dict | None = None
    created_at: datetime = field(default_factory=get_current_datetime)
