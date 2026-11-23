"""Resource usage counter port — current usage per billable resource.

One implementation per resource (odd/tasks/pro-feature-gate.md S5). Each
implementation counts on the table that owns the resource, with the owning
domain's own filters, using the caller's already-open session. It must never
open its own unit of work and never read ``subscription.metadata``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol
from uuid import UUID


class IResourceUsageCounter(Protocol):
    """Measures a tenant's current usage of one billable resource."""

    @property
    def resource(self) -> str:
        """Resource name this counter measures (e.g. ``"animals"``)."""
        ...

    async def count_for_tenant(self, tenant_id: UUID) -> int:
        """Return the tenant's current usage of :attr:`resource`."""
        ...


#: Resolves a counter by resource name, or ``None`` when no counter exists.
ResourceUsageCounterResolver = Callable[[str], IResourceUsageCounter | None]
