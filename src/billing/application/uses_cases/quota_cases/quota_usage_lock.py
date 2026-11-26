"""Quota usage lock port — mutual exclusion per ``(tenant, resource)`` (S6).

Counting usage and inserting the new row must be serialized, otherwise two
concurrent creates both count the same usage and both pass the check. The
implementation takes a transaction-scoped lock on the request's session, so
the mutex is released by the database when that transaction commits or rolls
back; the caller therefore has no release step and must never own a unit of
work of its own.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID


class IQuotaUsageLock(Protocol):
    """Serializes quota checks of one ``(tenant, resource)`` pair."""

    async def acquire(self, tenant_id: UUID, resource: str) -> None:
        """Block until the current transaction holds the mutex.

        The lock is held until the surrounding transaction ends, so the
        counter query and the insert that follows it observe the same
        serialized window.
        """
        ...
