from fastapi import Depends

from src.auth.domain.entities import UserEntity
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    GetCurrentUser,
)
from src.billing.application.ports.tenant_entitlements import (
    ITenantEntitlementsReader,
    TenantEntitlements,
    ensure_feature_entitled,
    is_feature_entitled,
)
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.exceptions import PlanRequiredError
from src.billing.domain.repositories import IPlanRepository
from src.common.infrastructure.persistence.uow import UnitOfWork
from src.common.infrastructure.presentation.dependencies.uow import GetUnitOfWork

#: Explicit plan ordering, lowest first, used only to name the cheapest plan
#: that grants a feature in the 403 message. No rank helper exists in domain.
_PLAN_TYPE_RANK: dict[PlanTypeEntity, int] = {
    PlanTypeEntity.FREE: 0,
    PlanTypeEntity.PRO: 1,
    PlanTypeEntity.ENTERPRISE: 2,
}


def _get_tenant_entitlements_reader(uow: GetUnitOfWork) -> ITenantEntitlementsReader:
    """Resolve the entitlement reader from the request's shared UoW."""
    return uow.get_repository(ITenantEntitlementsReader)


def _get_plan_repository(uow: GetUnitOfWork) -> IPlanRepository:
    """Resolve the plan listing used to name a granting plan."""
    return uow.get_repository(IPlanRepository)


async def _resolve_granting_plan_name(
    plan_repository: IPlanRepository,
    feature: str,
) -> str | None:
    """Return the cheapest plan that grants ``feature``, or ``None``."""
    plans = await plan_repository.list_all()
    granting = [
        plan for plan in plans if any(feature_entity.name == feature and feature_entity.enabled for feature_entity in plan.features)
    ]
    if not granting:
        return None
    cheapest = min(granting, key=lambda plan: _PLAN_TYPE_RANK.get(plan.plan_type, len(_PLAN_TYPE_RANK)))
    return cheapest.plan_type.name


async def _ensure_feature_access(
    feature: str,
    current_user: UserEntity,
    uow: UnitOfWork,
) -> None:
    """Read entitlement at request time and enforce the feature gate.

    Uses the injected, request-scoped UoW directly: it never enters ``async
    with uow`` nor disposes it, because every other dependency and use case of
    this request shares that same instance (S7).
    """
    tenant_id = current_user.tenant_id
    if tenant_id is None:
        raise PlanRequiredError(feature)

    entitlements: TenantEntitlements | None = await _get_tenant_entitlements_reader(uow).get_entitlements_for_tenant(tenant_id)
    if is_feature_entitled(entitlements, feature):
        return

    # Only name a granting plan when the tenant's current plan is known: with
    # no subscription (or no resolvable plan) the 403 stays plan-agnostic, so a
    # subscriptionless tenant is never told to buy the cheapest granting plan
    # -- which for a low-key feature would be FREE.
    plan_name: str | None = None
    if entitlements is not None:
        plan_name = await _resolve_granting_plan_name(_get_plan_repository(uow), feature)

    ensure_feature_entitled(entitlements, feature, plan_name=plan_name)


def require_feature(feature: str):
    """Create a FastAPI Depends guard that enforces a plan entitlement.

    Usage:
        @router.get("/reports/export", dependencies=[require_feature("reports.export")])
        async def export_endpoint(...): ...

    Raises PlanRequiredError (HTTP 403, ``plan_required_error``) when the
    tenant's current plan does not entitle ``feature``, when the subscription
    is not active, or when the tenant has no subscription or plan at all.
    """

    async def _feature_checker(current_user: GetCurrentUser, uow: GetUnitOfWork) -> None:
        await _ensure_feature_access(feature, current_user, uow)

    # Introspection hook only: lets tests and tooling read back which feature a
    # mounted dependency enforces. FastAPI ignores extra callable attributes, so
    # the request path is unchanged.
    _feature_checker.feature = feature  # type: ignore[attr-defined]

    return Depends(_feature_checker)


__all__ = ["require_feature"]
