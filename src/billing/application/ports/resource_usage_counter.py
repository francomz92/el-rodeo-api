"""Puerto de contador de uso de recursos — uso actual por recurso facturable.

Una implementación por recurso (odd/tasks/pro-feature-gate.md S5). Cada
implementación cuenta en la tabla dueña del recurso, con los filtros propios del
dominio dueño, usando la sesión ya abierta del llamador. Nunca debe abrir su
propia unidad de trabajo ni leer ``subscription.metadata``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol
from uuid import UUID


class IResourceUsageCounter(Protocol):
    """Mide el uso actual de un tenant sobre un recurso facturable."""

    @property
    def resource(self) -> str:
        """Nombre del recurso que mide este contador (por ejemplo, ``"animals"``)."""
        ...

    async def count_for_tenant(self, tenant_id: UUID) -> int:
        """Devuelve el uso actual del tenant sobre :attr:`resource`."""
        ...


#: Resuelve un contador por nombre de recurso, o ``None`` cuando no existe ninguno.
ResourceUsageCounterResolver = Callable[[str], IResourceUsageCounter | None]
