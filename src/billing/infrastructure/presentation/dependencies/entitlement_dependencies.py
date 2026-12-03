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

#: Orden explícito de planes, de menor a mayor, usado solo para nombrar el plan
#: más barato que otorga una feature en el mensaje 403. En dominio no existe helper de rank.
_PLAN_TYPE_RANK: dict[PlanTypeEntity, int] = {
    PlanTypeEntity.FREE: 0,
    PlanTypeEntity.PRO: 1,
    PlanTypeEntity.ENTERPRISE: 2,
}


def _get_tenant_entitlements_reader(uow: GetUnitOfWork) -> ITenantEntitlementsReader:
    """Resuelve el lector de entitlements desde el UoW compartido del request."""
    return uow.get_repository(ITenantEntitlementsReader)


def _get_plan_repository(uow: GetUnitOfWork) -> IPlanRepository:
    """Resuelve el listado de planes usado para nombrar un plan que otorga la feature."""
    return uow.get_repository(IPlanRepository)


async def _resolve_granting_plan_name(
    plan_repository: IPlanRepository,
    feature: str,
) -> str | None:
    """Devuelve el plan más barato que otorga ``feature``, o ``None``."""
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
    """Lee los entitlements en el momento del request y aplica el feature gate.

    Usa directamente el UoW inyectado y con alcance de request: nunca entra en
    ``async with uow`` ni lo libera, porque toda otra dependencia y use case de
    este request comparte esa misma instancia (S7).
    """
    tenant_id = current_user.tenant_id
    if tenant_id is None:
        raise PlanRequiredError(feature)

    entitlements: TenantEntitlements | None = await _get_tenant_entitlements_reader(uow).get_entitlements_for_tenant(tenant_id)
    if is_feature_entitled(entitlements, feature):
        return

    # Solo se nombra un plan que otorga la feature cuando el plan actual del tenant
    # es conocido: sin subscription (o sin plan resoluble) el 403 queda agnóstico de
    # plan, así que a un tenant sin subscription nunca se le dice que compre el plan
    # más barato que otorga la feature, que para una feature de bajo perfil sería FREE.
    plan_name: str | None = None
    if entitlements is not None:
        plan_name = await _resolve_granting_plan_name(_get_plan_repository(uow), feature)

    ensure_feature_entitled(entitlements, feature, plan_name=plan_name)


def require_feature(feature: str):
    """Crea un guard de FastAPI Depends que aplica una entitlement de plan.

    Uso:
        @router.get("/reports/export", dependencies=[require_feature("reports.export")])
        async def export_endpoint(...): ...

    Lanza PlanRequiredError (HTTP 403, ``plan_required_error``) cuando el plan
    actual del tenant no otorga ``feature``, cuando la subscription no está activa o
    cuando el tenant no tiene ninguna subscription ni plan.
    """

    async def _feature_checker(current_user: GetCurrentUser, uow: GetUnitOfWork) -> None:
        await _ensure_feature_access(feature, current_user, uow)

    # Solo hook de introspección: permite a los tests y a las herramientas leer qué
    # feature aplica una dependencia montada. FastAPI ignora los atributos extra de
    # un callable, así que el camino del request no cambia.
    _feature_checker.feature = feature  # type: ignore[attr-defined]

    return Depends(_feature_checker)


__all__ = ["require_feature"]
