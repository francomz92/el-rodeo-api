"""Puerto de lock de uso de quota — exclusión mutua por ``(tenant, resource)`` (S6).

Contar el uso e insertar la fila nueva deben serializarse, porque si no dos
altas concurrentes cuentan el mismo uso y ambas pasan la verificación. La
implementación toma un lock con alcance de transacción sobre la sesión del
request, así que el mutex lo libera la base cuando esa transacción hace commit o
rollback; el llamador, por lo tanto, no tiene paso de liberación y nunca debe ser
dueño de una unidad de trabajo propia.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID


class IQuotaUsageLock(Protocol):
    """Serializa las verificaciones de quota de un par ``(tenant, resource)``."""

    async def acquire(self, tenant_id: UUID, resource: str) -> None:
        """Bloquea hasta que la transacción actual sea dueña del mutex.

        El lock se mantiene hasta que termina la transacción que lo rodea, así
        que la consulta del contador y el insert que la sigue observan la misma
        ventana serializada.
        """
        ...
