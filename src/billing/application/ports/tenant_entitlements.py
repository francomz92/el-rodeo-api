"""Tenant entitlements port and the pure feature-gate decision.

One read answers "may this tenant use feature X right now": the tenant's
current plan together with the state of its current subscription
(odd/tasks/pro-feature-gate.md S6/S9). Resolving both in a single round trip
lets the gate read vigencia at request time, so ``expire_trials_task`` takes
effect on the next request without propagating capabilities anywhere.

The decision functions below are pure: they receive the already-resolved
entitlements and never touch a repository, a unit of work or the event loop.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from src.billing.domain.entities import PlanEntity, SubscriptionEntity
from src.billing.domain.exceptions import PlanRequiredError


@dataclass(frozen=True)
class TenantEntitlements:
    """The tenant's current plan and the subscription that grants it."""

    plan: PlanEntity
    subscription: SubscriptionEntity
    evaluated_at: datetime
    """Database clock captured in the same read that resolved the two above.

    The nightly batch judges eligibility with the database ``now()``; the gate
    uses this instant so both decide from one time source (R1).
    """

    @property
    def current_plan(self) -> str | None:
        """The tenant's current plan type value, when known."""
        return self.plan.plan_type.value


class ITenantEntitlementsReader(Protocol):
    """Read model for the feature gate: plan + subscription in one query."""

    async def get_entitlements_for_tenant(self, tenant_id: UUID) -> TenantEntitlements | None:
        """Resolve the tenant's entitlements from its latest subscription.

        Returns ``None`` when the tenant has no subscription row, or when its
        subscription does not resolve to a plan.
        """
        ...


def is_feature_entitled(entitlements: TenantEntitlements | None, feature: str) -> bool:
    """Decide whether the tenant may use ``feature`` right now.

    Fail-closed rules (S9):

    - unknown entitlements (no subscription / no resolvable plan) -> deny;
    - subscription not active -> deny (S6: read at request time);
    - subscription past its vigencia -> deny even while its status still reads
      active (``ACTIVE`` after ``current_period_end``, ``TRIAL`` after
      ``trial_end``), independent of the nightly reconciliation batch;
    - feature absent from the plan -> deny;
    - feature present with ``enabled == False`` -> deny, identical to absent;
    - feature present with ``enabled == True`` -> allow.
    """
    if entitlements is None:
        return False
    if not entitlements.subscription.is_active():
        return False
    if entitlements.subscription.is_expired(now=entitlements.evaluated_at):
        return False
    return any(feature_entity.name == feature and feature_entity.enabled for feature_entity in entitlements.plan.features)


def ensure_feature_entitled(
    entitlements: TenantEntitlements | None,
    feature: str,
    *,
    plan_name: str | None = None,
) -> None:
    """Raise ``PlanRequiredError`` unless ``feature`` is entitled.

    ``plan_name`` is the human-readable plan that would grant the feature,
    when the caller could determine it cheaply; otherwise the error omits the
    plan details (the 403 contract tolerates it).
    """
    if is_feature_entitled(entitlements, feature):
        return
    raise PlanRequiredError(
        feature,
        plan_name=plan_name,
        current_plan=entitlements.current_plan if entitlements is not None else None,
    )


__all__ = [
    "ITenantEntitlementsReader",
    "TenantEntitlements",
    "ensure_feature_entitled",
    "is_feature_entitled",
]
