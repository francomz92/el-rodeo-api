"""Quota policy — the pure quota-enforcement rule.

Decides whether a requested write still fits the tenant's plan quota. It is
I/O-free on purpose (odd/tasks/pro-feature-gate.md S7): the caller resolves
the matching quota from the plan and the current usage from the resource's
owning table (S5), then delegates the decision here.

Two rules shape the decision:

* the growth rule (S7 of ``pro-feature-gate.md``) — ``current_usage + delta``
  must not exceed the limit;
* the read-only rule (S2/S9 of ``odd/tasks/quota-enforcement.md``) — above the
  limit only writes that reduce usage pass. A ``NEUTRAL`` write (an edit that
  changes no counted row) is blocked exactly when usage is already above the
  limit, and a ``SHRINK`` write is always allowed: without that exception a
  tenant above the limit could not regularise itself, because selling and
  deactivating are writes too.

Kept out of ``CheckQuotaCase`` so quota math can be reused and tested
without a unit of work, and so a caller that already owns the shared
request-scoped UoW never re-enters it.
"""

from enum import StrEnum

from src.billing.domain.entities.plans import QuotaEntity
from src.billing.domain.exceptions import QuotaExceededException


class QuotaOperation(StrEnum):
    """What a write does to the usage counted for a resource (S9).

    The axis is the one ``odd/tasks/quota-enforcement.md`` S9 fixes: a write
    either adds usage (``GROW``), leaves it unchanged (``NEUTRAL``) or reduces
    it (``SHRINK``). Above the limit only ``SHRINK`` survives (S2), because
    otherwise a tenant above the limit could not regularise itself.
    """

    GROW = "grow"
    NEUTRAL = "neutral"
    SHRINK = "shrink"


def enforce_quota(
    *,
    quota: QuotaEntity | None,
    current_usage: int,
    delta: int = 1,
    resource_name: str,
    operation: QuotaOperation = QuotaOperation.GROW,
) -> None:
    """Enforce one quota rule against already-resolved values.

    Args:
        quota: The plan quota matching the resource, or ``None`` when the
            plan does not limit that resource (allowed).
        current_usage: Usage counted on the table that owns the resource.
        delta: The amount of resource a ``GROW`` requests. It is ignored for
            the other operations, which do not add usage by definition.
        resource_name: Resource being checked (e.g. ``"animals"``); only used
            to build the exception payload.
        operation: What the write does to the counted usage (S9). Defaults to
            ``GROW``, the pre-existing rule.

    Raises:
        QuotaExceededException: If a ``GROW`` would push usage over
            ``quota.limit``, or if a ``NEUTRAL`` write is attempted while
            usage is already above it (S2: read-only mode).

    Returns:
        None when the request fits the quota, is unlimited, or reduces usage.
    """
    if quota is None:
        # No quota defined for this resource — allow.
        return

    if quota.limit == -1:
        # Unlimited quota never blocks.
        return

    if operation is QuotaOperation.SHRINK:
        # S2: an operation that reduces usage is always allowed, otherwise a
        # tenant above the limit could never get back under it.
        return

    requested = delta if operation is QuotaOperation.GROW else 0
    if current_usage + requested > quota.limit:
        raise QuotaExceededException(
            resource_name=resource_name,
            limit=quota.limit,
            current_usage=current_usage,
        )
