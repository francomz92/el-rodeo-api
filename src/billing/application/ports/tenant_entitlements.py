"""Puerto de entitlements del tenant y la decisión pura del feature gate.

Una sola lectura responde "puede este tenant usar la funcionalidad X ahora
mismo": el plan vigente del tenant junto con el estado de su suscripción actual
(odd/tasks/pro-feature-gate.md S6/S9). Resolver ambos en un único viaje permite
que el gate lea la vigencia en tiempo de request, así ``expire_trials_task``
toma efecto en el siguiente request sin propagar capacidades a ningún lado.

Las funciones de decisión de abajo son puras: reciben los entitlements ya
resueltos y nunca tocan un repository, una unidad de trabajo ni el event loop.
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
    """El plan vigente del tenant y la suscripción que lo otorga."""

    plan: PlanEntity
    subscription: SubscriptionEntity
    evaluated_at: datetime
    """Reloj de la base capturado en la misma lectura que resolvió los dos campos anteriores.

    El batch nocturno juzga la elegibilidad con el ``now()`` de la base; el gate
    usa este instante para que ambos decidan a partir de una única fuente de
    tiempo (R1).
    """

    @property
    def current_plan(self) -> str | None:
        """El valor del tipo de plan vigente del tenant, cuando se conoce."""
        return self.plan.plan_type.value


class ITenantEntitlementsReader(Protocol):
    """Modelo de lectura para el feature gate: plan + suscripción en una sola consulta."""

    async def get_entitlements_for_tenant(self, tenant_id: UUID) -> TenantEntitlements | None:
        """Resuelve los entitlements del tenant a partir de su última suscripción.

        Devuelve ``None`` cuando el tenant no tiene fila de suscripción, o cuando
        su suscripción no resuelve a un plan.
        """
        ...


def is_feature_entitled(entitlements: TenantEntitlements | None, feature: str) -> bool:
    """Decide si el tenant puede usar ``feature`` ahora mismo.

    Reglas de fallo cerrado (S9):

    - entitlements desconocidos (sin suscripción / sin plan resoluble) -> se deniega;
    - suscripción no activa -> se deniega (S6: se lee en tiempo de request);
    - suscripción fuera de su vigencia -> se deniega incluso mientras su estado
      todavía indica activa (``ACTIVE`` después de ``current_period_end``,
      ``TRIAL`` después de ``trial_end``), con independencia del batch nocturno
      de conciliación;
    - funcionalidad ausente del plan -> se deniega;
    - funcionalidad presente con ``enabled == False`` -> se deniega, igual que si
      estuviera ausente;
    - funcionalidad presente con ``enabled == True`` -> se permite.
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
    """Lanza ``PlanRequiredError`` salvo que ``feature`` esté habilitada.

    ``plan_name`` es el plan legible que otorgaría la funcionalidad, cuando el
    llamador pudo determinarlo a bajo costo; si no, el error omite los detalles
    del plan (el contrato de 403 lo tolera).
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
