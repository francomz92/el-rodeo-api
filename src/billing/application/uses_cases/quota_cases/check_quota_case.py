"""CheckQuotaCase — checks resource quotas against plan limits.

Provides execute to enforce plan-level limits on resource usage.
Raises QuotaExceededException when a tenant exceeds their plan quota.
Supports skip_check flag for admin/internal bypass and -1 (unlimited)
quota values.

Rules that shape this case:

* S7 of ``odd/tasks/pro-feature-gate.md`` — the case must never own the unit
  of work. ``UnitOfWork`` is request-scoped and shared by every use case in
  the request, and leaving an ``async with`` block disposes the session, so
  this case operates on the injected UoW directly and the quota math lives in
  the pure ``domain/services/quota_policy.py``.
* S5 of the same document — current usage comes from the table that owns the
  resource, through an ``IResourceUsageCounter`` resolver.
  ``subscription.metadata`` is never read as a counter.
* S5 of ``odd/tasks/quota-enforcement.md`` — an absent subscription or an
  unresolvable plan fails closed as ``PlanRequiredError`` (HTTP 403), never as
  a bare ``ValueError`` that would surface as a 500. A database error during
  the check propagates: it never silently allows.
* S6 — counting and the caller's insert are serialized per ``(tenant,
  resource)`` through an ``IQuotaUsageLock`` taken on the request's
  transaction. PostgreSQL releases it on commit, so this case never releases
  it and never opens a second unit of work.
* S7 of ``odd/tasks/quota-enforcement.md`` — ``-1`` is unlimited, and a
  resource the plan does not limit is unrestricted, so neither spends the
  counter query nor the mutex.
* S2/S9 of the same document — the caller states whether the write grows,
  keeps or reduces usage. A reduction is always allowed (otherwise a tenant
  above the limit cannot regularise itself) and spends neither the counter
  query nor the mutex; a neutral write is blocked only above the limit.
* S10 — every rejection leaves one log record with ``tenant_id``,
  ``resource``, ``limit`` and ``usage``, and the rejection itself is
  unchanged (the same exception reaches the 409 handler).
"""

from uuid import UUID

from src.billing.application.ports.resource_usage_counter import (
    ResourceUsageCounterResolver,
)
from src.billing.application.uses_cases.quota_cases.quota_usage_lock import (
    IQuotaUsageLock,
)
from src.billing.domain.exceptions import PlanRequiredError, QuotaExceededException
from src.billing.domain.repositories import IPlanRepository, ISubscriptionRepository
from src.billing.domain.services.quota_policy import QuotaOperation, enforce_quota
from src.common.application.ports.uow import IUoW
from src.common.utils import log


class CheckQuotaCase:
    """Use case that enforces resource quotas per plan."""

    def __init__(
        self,
        uow: IUoW,
        usage_counter_resolver: ResourceUsageCounterResolver,
        usage_lock: IQuotaUsageLock | None = None,
    ) -> None:
        self.uow = uow
        self._resolve_usage_counter = usage_counter_resolver
        self._usage_lock = usage_lock

    async def execute(
        self,
        tenant_id: UUID,
        resource: str,
        delta: int = 1,
        skip_check: bool = False,
        operation: QuotaOperation = QuotaOperation.GROW,
    ) -> None:
        """Check if a tenant has quota available for the given resource.

        Args:
            tenant_id: The tenant to check quota for.
            resource: The resource name to check (e.g. "animals", "users").
            delta: The amount of resource a growth requests (default 1).
            skip_check: If True, bypass enforcement entirely.
            operation: What the write does to the counted usage (S9). A
                ``SHRINK`` is always allowed and resolves nothing; a
                ``NEUTRAL`` write is blocked only above the limit.

        Raises:
            PlanRequiredError: If the tenant has no subscription or its plan
                cannot be resolved (S5).
            QuotaExceededException: If the write does not fit the quota
                (growth over the limit, or any non-reduction above it).

        Returns:
            None if the quota check passes.
        """
        if skip_check:
            return

        # S2: a write that reduces usage is always allowed. Returning here also
        # keeps the promise that a reduction costs nothing: no subscription
        # lookup, no counter query and no mutex.
        if operation is QuotaOperation.SHRINK:
            return

        plan_repo = self.uow.get_repository(IPlanRepository)
        subscription_repo = self.uow.get_repository(ISubscriptionRepository)

        subscription = await subscription_repo.get_current_by_tenant(tenant_id)
        if subscription is None:
            raise PlanRequiredError(resource)

        plan = await plan_repo.get_by_id(subscription.plan_id)
        if plan is None:
            raise PlanRequiredError(resource)

        # Find matching quota by resource name
        quota = next((q for q in plan.quotas if q.name == resource), None)

        # S7: an unlimited (-1) or absent quota never blocks, so it must not
        # spend the usage query nor the mutex.
        if quota is None:
            # S7 also says an absent quota never blocks, but that is a plan
            # misconfiguration, not an intended unlimited quota: leaving it
            # silent would drop a billing control without any signal.
            log.warning(
                "Quota not configured: tenant_id={tenant_id} resource={resource} plan_id={plan_id}",
                tenant_id=str(tenant_id),
                resource=resource,
                plan_id=str(plan.id),
            )
            return
        if quota.limit == -1:
            return

        # S6: serialize the count below with the caller's insert. The lock is
        # held by the request's transaction until it commits or rolls back.
        if self._usage_lock is not None:
            await self._usage_lock.acquire(tenant_id, resource)

        # S5: usage is counted on the resource's owning table. A resource with
        # no registered counter has unknown usage, reported as 0.
        usage_counter = self._resolve_usage_counter(resource)
        current_usage = await usage_counter.count_for_tenant(tenant_id) if usage_counter is not None else 0

        try:
            enforce_quota(
                quota=quota,
                current_usage=current_usage,
                delta=delta,
                resource_name=resource,
                operation=operation,
            )
        except QuotaExceededException:
            # S10: every rejection is observable, with the four fields an
            # operator needs to explain it. The rejection itself is unchanged:
            # the same exception reaches the 409 handler.
            log.warning(
                "Quota rejected: tenant_id={tenant_id} resource={resource} limit={limit} usage={usage}",
                tenant_id=str(tenant_id),
                resource=resource,
                limit=quota.limit,
                usage=current_usage,
            )
            raise
