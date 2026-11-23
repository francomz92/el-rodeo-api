"""Quota policy — the pure quota-enforcement rule.

Decides whether a requested ``delta`` still fits the tenant's plan quota.
It is I/O-free on purpose (odd/tasks/pro-feature-gate.md S7): the caller
resolves the matching quota from the plan and the current usage from the
resource's owning table (S5), then delegates the decision here.

Kept out of ``CheckQuotaCase`` so quota math can be reused and tested
without a unit of work, and so a caller that already owns the shared
request-scoped UoW never re-enters it.
"""

from src.billing.domain.entities.plans import QuotaEntity
from src.billing.domain.exceptions import QuotaExceededException


def enforce_quota(
    *,
    quota: QuotaEntity | None,
    current_usage: int,
    delta: int,
    resource_name: str,
) -> None:
    """Enforce one quota rule against already-resolved values.

    Args:
        quota: The plan quota matching the resource, or ``None`` when the
            plan does not limit that resource (allowed).
        current_usage: Usage counted on the table that owns the resource.
        delta: The amount of resource being requested.
        resource_name: Resource being checked (e.g. ``"animals"``); only used
            to build the exception payload.

    Raises:
        QuotaExceededException: If ``current_usage + delta > quota.limit``.

    Returns:
        None when the request fits the quota.
    """
    if quota is None:
        # No quota defined for this resource — allow.
        return

    if quota.limit == -1:
        # Unlimited quota never blocks.
        return

    if current_usage + delta > quota.limit:
        raise QuotaExceededException(
            resource_name=resource_name,
            limit=quota.limit,
            current_usage=current_usage,
        )
