from uuid import UUID, uuid4

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from src.common.domain.repositories.audit_repository_port import IAuditRepository
from src.common.infrastructure.persistence.models import AuditLog
from src.common.utils.date_utils import get_current_datetime


def _json_safe(value: object) -> object:
    """Convierte a cadenas los valores no serializables a JSON.

    Maneja UUID, datetime, date y cualquier otro tipo que el codificador JSON
    de Python no pueda serializar (p. ej. ``func.now()`` de SQLAlchemy).
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _json_safe_dict(values: dict | None) -> dict | None:
    """Convierte de forma recursiva los valores del dict a tipos seguros para JSON."""
    if values is None:
        return None
    return {k: _json_safe(v) for k, v in values.items()}


class AuditRepository(IAuditRepository):
    """Cola en memoria que acumula entradas de auditoría y las vuelca
    en bloque mediante INSERT de SQLAlchemy Core dentro de la misma transacción.

    Se conecta al UnitOfWork mediante un hook before_commit registrado en el
    momento de construir el UoW.
    """

    def __init__(self) -> None:
        self._queue: list[dict] = []

    def record(
        self,
        action: str,
        entity_type: str,
        entity_id: UUID,
        tenant_id: UUID | None = None,
        user_id: UUID | None = None,
        old_values: dict | None = None,
        new_values: dict | None = None,
        metadata: dict | None = None,
        ip_address: str | None = None,
    ) -> None:
        """Añade una entrada de auditoría estructurada a la cola en memoria.

        Los valores no serializables a JSON (UUID, datetime) de old_values,
        new_values y metadata se convierten a cadenas de forma automática.
        """
        self._queue.append(
            {
                "id": uuid4(),
                "tenant_id": tenant_id,
                "user_id": user_id,
                "action": action,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "old_values": _json_safe_dict(old_values),
                "new_values": _json_safe_dict(new_values),
                "metadata": _json_safe_dict(metadata),
                "ip_address": ip_address,
                "created_at": get_current_datetime(),
            }
        )

    async def flush(self, connection: AsyncConnection) -> None:
        """Hace INSERT masivo de todas las entradas en cola y vacía la cola.

        Usa DML de SQLAlchemy Core directamente sobre la tabla audit_log, de
        forma consistente con el patrón de repository existente en el proyecto.
        """
        if not self._queue:
            return

        stmt = insert(AuditLog.__table__).values(self._queue)  # type: ignore
        await connection.execute(stmt)
        self._queue.clear()

    def clear(self) -> None:
        """Descarta las entradas en cola sin persistirlas (p. ej. ante un rollback)."""
        self._queue.clear()

    def queue_length(self) -> int:
        """Devuelve el número de entradas pendientes de volcado."""
        return len(self._queue)
