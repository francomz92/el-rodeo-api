"""Integration pin for the plan-agnostic 403 body (odd/tasks/pro-feature-gate.md S3/S9).

A tenant with **no subscription** has no known current plan, so the gate must
not name a target plan: the response is the generic "superior plan" payload
with empty ``details``. Naming the cheapest granting plan would tell a
subscriptionless tenant to buy FREE for low-key features, which is wrong.

This module asserts that body over a real gated router (``GET /cattle/animals``,
gated with ``cattle.read``), not over a throwaway probe router.

Requires a reachable PostgreSQL test database.
"""

from uuid import UUID

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import delete, select

from src.billing.infrastructure.persistence.models._subscriptions import (
    Subscription as SubscriptionModel,
)

pytestmark = [
    pytest.mark.asyncio,
]

#: A real router the gate protects; anything gated by ``cattle.read`` serves.
GATED_PATH = "/cattle/animals"

#: Exact S3 message used when no plan can be named from the current plan.
GENERIC_MESSAGE = "Esta funcionalidad requiere un plan superior"


async def _remove_subscription(seed_session, tenant_id: UUID) -> None:
    """Drop the tenant's subscription row (the suite-wide seed adds one)."""
    await seed_session.execute(
        delete(SubscriptionModel).where(SubscriptionModel.tenant_id == tenant_id),
    )
    await seed_session.commit()


async def _has_subscription(seed_session, tenant_id: UUID) -> bool:
    result = await seed_session.execute(
        select(SubscriptionModel.id).where(SubscriptionModel.tenant_id == tenant_id),
    )
    return result.scalar_one_or_none() is not None


@pytest_asyncio.fixture(scope="function")
async def tenant_without_subscription(
    seed_session,
    test_tenant_id: UUID,
    _ensure_tenant_entitlements,
) -> UUID:
    """Give the test a tenant whose entitlements row was explicitly removed.

    ``_ensure_tenant_entitlements`` is requested explicitly to pin the order:
    the suite-wide autouse seed runs first and this fixture then deletes the row
    it created, so the no-subscription case is real and not merely untested.

    Nothing leaks into sibling tests: ``test_tenant_id`` creates a brand-new
    tenant per test and the subscription table is keyed by that tenant id, so
    only this test's tenant loses its row.
    """
    await _remove_subscription(seed_session, test_tenant_id)
    assert await _has_subscription(seed_session, test_tenant_id) is False
    return test_tenant_id


class TestPlanRequiredPayloadWithoutSubscription:
    async def test_generic_403_body_on_a_real_gated_router(
        self,
        client: AsyncClient,
        tenant_without_subscription: UUID,
    ) -> None:
        """S3/S9: no subscription -> 403, generic message, empty details."""
        response = await client.get(GATED_PATH)

        assert response.status_code == 403
        body = response.json()
        assert body["success"] is False
        assert body["error"]["code"] == "plan_required_error"
        assert body["error"]["message"] == GENERIC_MESSAGE
        assert body["error"]["details"] == []
        assert "timestamp" in body
