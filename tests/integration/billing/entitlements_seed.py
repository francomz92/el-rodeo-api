"""Shared ORM seeding of the plan entitlement catalog for HTTP integration tests.

``data/plans_data.sql`` is never applied to the test database, so every suite
that reaches a feature-gated router has to seed the same catalog shape itself
(odd/tasks/pro-feature-gate.md S1/S2). This module is that single seed:

* plan ids and prices come from ``plan_stub.static_plan`` so the billing
  suites keep finding the deterministic rows they were written against;
* the feature matrix mirrors the seed catalog verbatim, including the ten
  keys listed explicitly on every plan (absent and ``enabled: false`` both
  deny, but the catalog is self-describing);
* the subscription is upserted per tenant, because ``subscriptions.tenant_id``
  is UNIQUE.

Only ``features``/``description`` are refreshed on an existing plan row, the
same rule ``plans_data.sql`` follows, so live/staged prices are never
rewritten by a test.

Two seeding styles live here, and the difference matters:

* ``seed_tenant_entitlements`` is the *force* seed: it moves the tenant onto
  the requested plan. Gate-behaviour tests use it to pin a plan.
* ``ensure_tenant_entitlements`` is the *ensure* seed: it does nothing at all
  for a tenant that already has a subscription. The suite-wide autouse seed
  in ``tests/integration/conftest.py`` uses it so it can never fight a suite
  that owns plan state (plan changes, trials, gate tests).
"""

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.infrastructure.persistence.models._plans import Plan as PlanModel
from src.billing.infrastructure.persistence.models._subscriptions import (
    Subscription as SubscriptionModel,
)
from tests.integration.billing.plan_stub import static_plan

#: The closed set of ten feature keys (S2).
FEATURE_KEYS: tuple[str, ...] = (
    "cattle.read",
    "cattle.write",
    "calendar.read",
    "calendar.write",
    "finance.read",
    "finance.write",
    "market.read",
    "market.write",
    "reports.read",
    "reports.export",
)

#: Keys each plan does NOT grant, straight from the S1 matrix. Every plan
#: still lists all ten keys, with ``enabled: false`` for these.
_DENIED_KEYS: dict[PlanTypeEntity, frozenset[str]] = {
    PlanTypeEntity.FREE: frozenset(
        {
            "calendar.write",
            "finance.read",
            "finance.write",
            "market.read",
            "market.write",
            "reports.read",
            "reports.export",
        }
    ),
    PlanTypeEntity.PRO: frozenset({"reports.export"}),
    PlanTypeEntity.ENTERPRISE: frozenset(),
}


def plan_features(plan_type: PlanTypeEntity) -> list[dict[str, object]]:
    """Return the stored feature list for ``plan_type`` (S1 matrix)."""
    denied = _DENIED_KEYS[plan_type]
    return [{"name": key, "enabled": key not in denied} for key in FEATURE_KEYS]


async def _get_plan(session: AsyncSession, plan_type: PlanTypeEntity) -> PlanModel | None:
    result = await session.execute(select(PlanModel).where(PlanModel.plan_type == plan_type.value))
    return result.scalar_one_or_none()


async def set_plan_features(
    session: AsyncSession,
    plan_type: PlanTypeEntity,
    features: list[dict[str, object]],
) -> UUID:
    """Replace the stored feature list of ``plan_type`` (must already exist)."""
    plan = await _get_plan(session, plan_type)
    if plan is None:
        raise AssertionError(f"plan '{plan_type.value}' is not seeded")
    plan.features = features
    await session.commit()
    return plan.id


async def set_plan_quotas(
    session: AsyncSession,
    plan_type: PlanTypeEntity,
    quotas: list[dict[str, object]],
) -> UUID:
    """Replace the stored quota list of ``plan_type`` (must already exist).

    ``upsert_plan`` never rewrites quotas (the catalog is owned by
    ``data/plans_data.sql``), so a quota-enforcement test states the limits it
    needs here and restores them afterwards.
    """
    plan = await _get_plan(session, plan_type)
    if plan is None:
        raise AssertionError(f"plan '{plan_type.value}' is not seeded")
    plan.quotas = quotas
    await session.commit()
    return plan.id


async def upsert_plan(session: AsyncSession, plan_type: PlanTypeEntity) -> UUID:
    """Insert the plan row for ``plan_type`` or refresh its stored features."""
    entity = static_plan(plan_type)
    plan = await _get_plan(session, plan_type)
    features = plan_features(plan_type)
    if plan is None:
        session.add(
            PlanModel(
                id=entity.id,
                plan_type=plan_type.value,
                name=entity.name,
                description=entity.description,
                features=features,
                quotas=[],
                price_monthly=(entity.price_monthly.amount if entity.price_monthly else None),
                price_yearly=(entity.price_yearly.amount if entity.price_yearly else None),
                is_active=True,
            )
        )
        await session.commit()
        return entity.id
    plan.features = features
    await session.commit()
    return plan.id


async def _get_subscription(
    session: AsyncSession,
    tenant_id: UUID,
) -> SubscriptionModel | None:
    """Return the tenant's subscription row, if it has one."""
    result = await session.execute(
        select(SubscriptionModel).where(SubscriptionModel.tenant_id == tenant_id),
    )
    return result.scalar_one_or_none()


async def point_tenant_subscription(
    session: AsyncSession,
    tenant_id: UUID,
    plan_id: UUID,
    status: SubscriptionStatus = SubscriptionStatus.ACTIVE,
) -> UUID:
    """Point the tenant's one subscription row at ``plan_id`` (upsert).

    ``subscriptions.tenant_id`` is UNIQUE, so every caller that needs a
    tenant on a given plan goes through this upsert instead of adding a
    second row. Plan rows are not touched: callers that also need the
    catalog use ``upsert_plan`` or ``seed_tenant_entitlements``.
    """
    existing = await _get_subscription(session, tenant_id)
    if existing is not None:
        existing.plan_id = plan_id
        existing.status = status.value
        await session.commit()
        return existing.id

    now = datetime.now(tz=timezone.utc)
    subscription = SubscriptionModel(
        id=uuid4(),
        tenant_id=tenant_id,
        plan_id=plan_id,
        status=status.value,
        current_period_start=now - timedelta(days=10),
        current_period_end=now + timedelta(days=20),
    )
    session.add(subscription)
    await session.commit()
    return subscription.id


async def seed_tenant_entitlements(
    session: AsyncSession,
    tenant_id: UUID,
    plan_type: PlanTypeEntity = PlanTypeEntity.ENTERPRISE,
    status: SubscriptionStatus = SubscriptionStatus.ACTIVE,
) -> UUID:
    """Force the tenant onto ``plan_type`` with ``status``.

    Upserts the catalog row and the subscription: a tenant keeps exactly one
    subscription row, so calling this again moves the same tenant between
    plans (which is what the plan-change and gate tests need).
    """
    plan_id = await upsert_plan(session, plan_type)
    return await point_tenant_subscription(session, tenant_id, plan_id, status)


async def ensure_tenant_entitlements(
    session: AsyncSession,
    tenant_id: UUID,
    plan_type: PlanTypeEntity = PlanTypeEntity.ENTERPRISE,
    status: SubscriptionStatus = SubscriptionStatus.ACTIVE,
) -> UUID | None:
    """Ensure-style seed: never impose a plan on a tenant that already has one.

    Returns the id of the subscription it created, or ``None`` when the
    tenant already had a subscription row — in which case nothing is written
    at all, so a suite that owns plan state keeps exactly the plan, status
    and period it set up.
    """
    if await _get_subscription(session, tenant_id) is not None:
        return None
    return await seed_tenant_entitlements(session, tenant_id, plan_type, status)


__all__ = [
    "FEATURE_KEYS",
    "ensure_tenant_entitlements",
    "plan_features",
    "point_tenant_subscription",
    "seed_tenant_entitlements",
    "set_plan_features",
    "set_plan_quotas",
    "upsert_plan",
]
