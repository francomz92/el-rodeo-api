from abc import ABC, abstractmethod
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection


class IAuditRepository(ABC):
    """Puerto para registrar entradas del registro de auditoría.

    Las implementaciones encolan las entradas en memoria y las vuelcan en bloque
    mediante un hook before-commit de la UoW, dentro de la misma transacción.
    """

    @abstractmethod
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
        """Registra una entrada de auditoría en la cola en memoria.

        La entrada no se persiste hasta que se llama a flush() (normalmente
        mediante el hook before_commit de la UoW).
        """
        ...

    @abstractmethod
    async def flush(self, connection: AsyncConnection) -> None:
        """Persiste todas las entradas encoladas dentro de la transacción indicada."""
        ...

    @abstractmethod
    def clear(self) -> None:
        """Descarta las entradas encoladas sin persistirlas (por ejemplo, en un rollback)."""
        ...

    @abstractmethod
    def queue_length(self) -> int:
        """Devuelve el número de entradas que esperan ser volcadas."""
        ...
