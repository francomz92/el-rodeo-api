"""Integration tests for the PRO feature gate (odd/tasks/pro-feature-gate.md S6/S8/S9).

A throwaway router is mounted on the test app exactly as a production router
would use the gate (router-level dependencies), so the wiring is exercised
over HTTP without touching the real routers (that wiring is task T5).

Requires a reachable PostgreSQL test database.
"""

from uuid import UUID

import pytest
from fastapi import APIRouter
from httpx import AsyncClient
from sqlalchemy import delete, select, update

from main import app
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    is_authenticated_current_user,
)
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.infrastructure.persistence.models._plans import Plan as PlanModel
from src.billing.infrastructure.persistence.models._subscriptions import (
    Subscription as SubscriptionModel,
)
from src.billing.infrastructure.presentation.dependencies.entitlement_dependencies import (
    require_feature,
)
from tests.integration.billing.entitlements_seed import point_tenant_subscription
from tests.integration.billing.plan_stub import static_plan

pytestmark = [
    pytest.mark.asyncio,
]

GATE_PREFIX = "/__feature_gate_probe__"


def _mount_gated_route(feature: str, path: str) -> None:
    """Mount a throwaway router whose handler is gated by ``feature``."""
    router = APIRouter(
        dependencies=[is_authenticated_current_user, require_feature(feature)],
    )

    @router.get(path)
    async def _probe() -> dict[str, bool]:
        return {"ran": True}

    app.include_router(router)


_mount_gated_route("cattle.read", f"{GATE_PREFIX}/cattle-read")
_mount_gated_route("reports.export", f"{GATE_PREFIX}/reports-export")
_mount_gated_route("finance.read", f"{GATE_PREFIX}/finance-read")


# ── Seeding helpers (ORM only — data/plans_data.sql is not applied to tests) ──
async def _seed_plan(
    seed_session,
    plan_type: PlanTypeEntity,
    features: list[dict] | None = None,
) -> UUID:
    """Insert (or refresh in place) the plan row of ``plan_type``, return its id.

    The id comes from the shared ``plan_stub`` fixtures so this module keeps
    the deterministic plan ids the rest of the billing integration suite
    relies on.
    """
    plan_entity = static_plan(plan_type)
    existing = (
        await seed_session.execute(
            select(PlanModel).where(PlanModel.plan_type == plan_type.value),
        )
    ).scalar_one_or_none()
    if existing is None:
        existing = PlanModel(
            id=plan_entity.id,
            plan_type=plan_entity.plan_type.value,
            name=plan_entity.name,
            description=plan_entity.description,
            features=features or [],
            quotas=[],
            price_monthly=(plan_entity.price_monthly.amount if plan_entity.price_monthly else None),
            price_yearly=(plan_entity.price_yearly.amount if plan_entity.price_yearly else None),
            is_active=True,
        )
        seed_session.add(existing)
    else:
        existing.features = features or []
    await seed_session.commit()
    return existing.id


async def _seed_subscription(
    seed_session,
    tenant_id: UUID,
    plan_id: UUID,
    status: SubscriptionStatus = SubscriptionStatus.ACTIVE,
) -> UUID:
    """Put the tenant's subscription on ``plan_id`` (upsert, single row).

    ``subscriptions.tenant_id`` is UNIQUE and the suite-wide autouse fixture
    may already have entitled this tenant, so the row is upserted through the
    shared seed helper instead of being inserted a second time.
    """
    return await point_tenant_subscription(seed_session, tenant_id, plan_id, status)


async def _remove_subscription(seed_session, tenant_id: UUID) -> None:
    """Drop the tenant's subscription row (the suite-wide seed usually adds one)."""
    await seed_session.execute(
        delete(SubscriptionModel).where(SubscriptionModel.tenant_id == tenant_id),
    )
    await seed_session.commit()


async def _set_subscription_status(
    seed_session,
    tenant_id: UUID,
    status: SubscriptionStatus,
) -> None:
    """Change the stored subscription status (what expire_trials_task does)."""
    await seed_session.execute(
        update(SubscriptionModel)
        .where(SubscriptionModel.tenant_id == tenant_id)
        .values(status=status.value),
    )
    await seed_session.commit()


class TestFeatureGateApi:
    async def test_allowed_feature_reaches_the_handler(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
    ) -> None:
        """S8/S9: a feature the tenant's active plan grants is served."""
        plan_id = await _seed_plan(
            seed_session,
            PlanTypeEntity.FREE,
            features=[{"name": "cattle.read", "enabled": True}],
        )
        await _seed_subscription(seed_session, test_tenant_id, plan_id)

        response = await client.get(f"{GATE_PREFIX}/cattle-read")

        assert response.status_code == 200
        assert response.json() == {"ran": True}

    async def test_disabled_feature_is_denied_with_the_s3_payload(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
    ) -> None:
        """S3/S9: ``enabled: false`` is blocked with the canonical 403 body."""
        plan_id = await _seed_plan(
            seed_session,
            PlanTypeEntity.FREE,
            features=[{"name": "reports.export", "enabled": False}],
        )
        await _seed_plan(
            seed_session,
            PlanTypeEntity.ENTERPRISE,
            features=[{"name": "reports.export", "enabled": True}],
        )
        await _seed_subscription(seed_session, test_tenant_id, plan_id)

        response = await client.get(f"{GATE_PREFIX}/reports-export")

        assert response.status_code == 403
        body = response.json()
        assert body["success"] is False
        assert body["error"]["code"] == "plan_required_error"
        assert body["error"]["message"] == "Esta funcionalidad requiere el plan ENTERPRISE"
        assert body["error"]["details"] == [
            {"field": "plan_type", "message": "actual: free, requerido: enterprise"},
        ]
        assert "timestamp" in body

    async def test_absent_feature_is_denied(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
    ) -> None:
        """S9: a feature missing from the plan is denied like a disabled one."""
        plan_id = await _seed_plan(
            seed_session,
            PlanTypeEntity.FREE,
            features=[{"name": "cattle.read", "enabled": True}],
        )
        await _seed_plan(
            seed_session,
            PlanTypeEntity.PRO,
            features=[{"name": "finance.read", "enabled": True}],
        )
        await _seed_subscription(seed_session, test_tenant_id, plan_id)

        response = await client.get(f"{GATE_PREFIX}/finance-read")

        assert response.status_code == 403
        body = response.json()
        assert body["error"]["code"] == "plan_required_error"
        assert body["error"]["details"] == [
            {"field": "plan_type", "message": "actual: free, requerido: pro"},
        ]

    async def test_tenant_without_subscription_is_denied(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
    ) -> None:
        """S9: no subscription means no entitlements, so the gate fails closed.

        The suite-wide autouse fixture entitles the default tenant, so the
        subscriptionless case is built explicitly by dropping the row.
        """
        await _remove_subscription(seed_session, test_tenant_id)

        response = await client.get(f"{GATE_PREFIX}/cattle-read")

        assert response.status_code == 403
        assert response.json()["error"]["code"] == "plan_required_error"

    async def test_gate_reads_subscription_state_at_request_time(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
    ) -> None:
        """S6: flipping the subscription status changes the next request's outcome."""
        plan_id = await _seed_plan(
            seed_session,
            PlanTypeEntity.FREE,
            features=[{"name": "cattle.read", "enabled": True}],
        )
        await _seed_subscription(seed_session, test_tenant_id, plan_id)

        allowed = await client.get(f"{GATE_PREFIX}/cattle-read")
        assert allowed.status_code == 200

        await _set_subscription_status(seed_session, test_tenant_id, SubscriptionStatus.EXPIRED)

        denied = await client.get(f"{GATE_PREFIX}/cattle-read")
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "plan_required_error"
