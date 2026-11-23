"""CheckQuotaCase — checks resource quotas against plan limits.

Provides execute to enforce plan-level limits on resource usage.
Raises QuotaExceededException when a tenant exceeds their plan quota.
Supports skip_check flag for admin/internal bypass and -1 (unlimited)
quota values.

Two rules from odd/tasks/pro-feature-gate.md shape this case:

* S7 — the case must never own the unit of work. ``UnitOfWork`` is
  request-scoped and shared by every use case in the request, and leaving an
  ``async with`` block disposes the session, so this case operates on the
  injected UoW directly and the quota math lives in the pure
  ``domain/services/quota_policy.py``.
* S5 — current usage comes from the table that owns the resource, through an
  ``IResourceUsageCounter`` resolver. ``subscription.metadata`` is never read
  as a counter.
"""

from uuid import UUID

from src.billing.application.ports.resource_usage_counter import (
    ResourceUsageCounterResolver,
)
from src.billing.domain.repositories import IPlanRepository, ISubscriptionRepository
from src.billing.domain.services.quota_policy import enforce_quota
from src.common.application.ports.uow import IUoW


class CheckQuotaCase:
    """Use case that enforces resource quotas per plan."""

    def __init__(
        self,
        uow: IUoW,
        usage_counter_resolver: ResourceUsageCounterResolver,
    ) -> None:
        self.uow = uow
        self._resolve_usage_counter = usage_counter_resolver

    async def execute(
        self,
        tenant_id: UUID,
        resource: str,
        delta: int = 1,
        skip_check: bool = False,
    ) -> None:
        """Check if a tenant has quota available for the given resource.

        Args:
            tenant_id: The tenant to check quota for.
            resource: The resource name to check (e.g. "animals", "users").
            delta: The amount of resource being requested (default 1).
            skip_check: If True, bypass enforcement entirely.

        Raises:
            QuotaExceededException: If current_usage + delta > limit.

        Returns:
            None if the quota check passes.
        """
        if skip_check:
            return

        plan_repo = self.uow.get_repository(IPlanRepository)
        subscription_repo = self.uow.get_repository(ISubscriptionRepository)

        subscription = await subscription_repo.get_current_by_tenant(tenant_id)
        if subscription is None:
            raise ValueError(f"No existe una suscripción para el tenant {tenant_id}")

        plan = await plan_repo.get_by_id(subscription.plan_id)
        if plan is None:
            raise ValueError(f"No existe el plan {subscription.plan_id}")

        # Find matching quota by resource name
        quota = next((q for q in plan.quotas if q.name == resource), None)

        # S5: usage is counted on the resource's owning table. A resource with
        # no registered counter has unknown usage, reported as 0.
        usage_counter = self._resolve_usage_counter(resource)
        current_usage = await usage_counter.count_for_tenant(tenant_id) if usage_counter is not None else 0

        enforce_quota(
            quota=quota,
            current_usage=current_usage,
            delta=delta,
            resource_name=resource,
        )
