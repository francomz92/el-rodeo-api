"""Regression: billing, auth and health are never plan-gated (T5 / S1).

S1 closes the gate over five feature modules and nothing else: a FREE tenant
must still be able to pay (billing), log in and manage its users (auth), and
the health probe must answer without a plan at all. This suite runs on a FREE
plan so any accidental gating shows up as a `plan_required_error`
(odd/tasks/pro-feature-gate.md S3) instead of the expected payload.
"""

import pytest
from httpx import AsyncClient

from src.billing.domain.constants.plans import PlanTypeEntity
from tests.integration.billing.entitlements_seed import seed_tenant_entitlements

pytestmark = [pytest.mark.asyncio]

#: Unauthenticated probe, answered before any tenant is resolved.
HEALTH_PATH = "/health"

#: Billing endpoints a FREE tenant needs to be able to reach.
BILLING_PATHS = ("/billing/subscriptions", "/billing/payments")

#: Auth endpoints a FREE tenant needs to be able to reach.
AUTH_PATHS = ("/auth/users/me", "/auth/users")


def _assert_not_plan_gated(response, path: str) -> None:
    """Assert ``response`` is the endpoint's own answer, not the gate's 403."""
    assert response.status_code == 200, f"{path} -> {response.status_code}: {response.text}"
    if "plan_required_error" in response.text:
        raise AssertionError(f"{path} is plan-gated but must never be: {response.text}")


class TestNeverGatedEndpoints:
    """A FREE tenant keeps billing, auth and health reachable."""

    async def test_health_is_not_gated(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """The health probe answers even on the cheapest plan."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.FREE)

        response = await client.get(HEALTH_PATH)

        assert response.status_code == 200, response.text

    async def test_billing_endpoints_stay_reachable_on_free(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """A FREE tenant can still read its subscription and payments."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.FREE)

        for path in BILLING_PATHS:
            _assert_not_plan_gated(await client.get(path), path)

    async def test_auth_endpoints_stay_reachable_on_free(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """A FREE tenant can still resolve its profile and list its users."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.FREE)

        for path in AUTH_PATHS:
            _assert_not_plan_gated(await client.get(path), path)
