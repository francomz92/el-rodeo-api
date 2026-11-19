"""Integration tests for GET /billing/payments.

Requires a running PostgreSQL with the test database.
The client fixture from tests/integration/conftest.py bypasses auth
and provides a tenant, user, and DB connection.

Seeds are tenant-isolated: the client fixture draws a fresh test tenant
per test (function-scoped), so every seeded payment only ever affects
its own test's totals.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from src.billing.domain.constants.payments import PaymentStatus
from src.billing.infrastructure.persistence.models._payments import (
    Payment as PaymentModel,
)
from src.billing.infrastructure.persistence.models._subscriptions import (
    Subscription as SubscriptionModel,
)
from src.common.application.pagination.cursor import encode_cursor
from tests.integration.billing.plan_stub import StaticPlanRepository

pytestmark = [
    pytest.mark.asyncio,
]


async def _seed_plan_and_subscription(
    seed_session,
    tenant_id,
) -> UUID:
    """Create a plan + subscription row and return the subscription ID.

    Uses PlanRepository's deterministic plan IDs so cross-test lookups work.
    """
    from sqlalchemy import select

    from src.billing.domain.constants.plans import PlanTypeEntity
    from src.billing.infrastructure.persistence.models._plans import (
        Plan as PlanModel,
    )

    sub_id = uuid4()
    now = datetime.now(tz=timezone.utc)

    # Use stable plan ID from the PlanRepository seed data
    plan_repo = StaticPlanRepository()
    pro_plan = await plan_repo.get_by_plan_type(PlanTypeEntity.PRO)
    plan_id = pro_plan.id

    # Check if a plan already exists (shared DB across tests in a session)
    existing = await seed_session.execute(select(PlanModel).where(PlanModel.plan_type == "pro"))
    if existing.scalar_one_or_none() is None:
        plan = PlanModel(
            id=plan_id,
            name="Test Plan",
            plan_type="pro",
            price_monthly=Decimal("15.00"),
            price_yearly=Decimal("150.00"),
        )
        seed_session.add(plan)
        await seed_session.flush()

    sub = SubscriptionModel(
        id=sub_id,
        tenant_id=tenant_id,
        plan_id=plan_id,
        status="active",
        current_period_start=now - timedelta(days=10),
        current_period_end=now + timedelta(days=20),
    )
    seed_session.add(sub)
    await seed_session.commit()
    return sub_id


async def _seed_payments(
    seed_session,
    tenant_id,
    count: int = 3,
    sub_id=None,
) -> list:
    """Insert payment rows for a tenant and return their models."""
    if sub_id is None:
        sub_id = uuid4()
    payments = []
    for i in range(count):
        pm = PaymentModel(
            id=uuid4(),
            tenant_id=tenant_id,
            subscription_id=sub_id,
            status=PaymentStatus.APPROVED.value,
            amount=Decimal(f"{15 + i}.00"),
            currency="ARS",
            description=f"Plan Pro payment {i + 1}",
        )
        seed_session.add(pm)
        payments.append(pm)
    await seed_session.commit()
    return payments


class TestPaymentHistoryApi:
    """Tests for GET /billing/payments — CursorPage envelope."""

    async def test_returns_cursor_page_of_payments(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ):
        """Seeded payments come back in the CursorPage envelope, limited."""
        sub_id = await _seed_plan_and_subscription(seed_session, test_tenant_id)
        await _seed_payments(seed_session, test_tenant_id, count=3, sub_id=sub_id)

        response = await client.get("/billing/payments", params={"limit": 2})

        assert response.status_code == 200, response.text
        data = response.json()
        assert set(data.keys()) == {"items", "cursor", "next_cursor", "total", "has_next"}
        assert len(data["items"]) == 2
        assert data["total"] == 3
        assert data["cursor"] is not None
        assert isinstance(data["next_cursor"], str) and data["next_cursor"]

    async def test_returns_empty_list_for_new_tenant(
        self,
        client: AsyncClient,
    ):
        """A tenant with no payments gets an empty, well-formed page."""
        response = await client.get("/billing/payments")

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["items"] == []
        assert data["total"] == 0
        assert data["next_cursor"] is None

    async def test_reject_unauthenticated(
        self,
    ):
        """4.9 Request without valid auth returns 401/403."""
        from tests.integration.conftest import app as _test_app

        transport = __import__("httpx").ASGITransport(app=_test_app)
        async with __import__("httpx").AsyncClient(transport=transport, base_url="http://test") as anon_client:
            response = await anon_client.get("/billing/payments")
            assert response.status_code in (401, 403)

    async def test_default_limit_applies(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ):
        """Without params the default limit applies while total counts all rows."""
        sub_id = await _seed_plan_and_subscription(seed_session, test_tenant_id)
        await _seed_payments(seed_session, test_tenant_id, count=21, sub_id=sub_id)

        response = await client.get("/billing/payments")

        assert response.status_code == 200, response.text
        data = response.json()
        # StandardQueryParams default limit = pagination.ROW_PER_PAGE (20)
        assert len(data["items"]) == 20
        assert data["total"] == 21
        assert isinstance(data["next_cursor"], str) and data["next_cursor"]


class TestListPaymentsCursorIntegration:
    """GET /billing/payments — keyset cursor contract for FE navigation."""

    async def test_cursor_page_follows_listing_order_and_honors_sent_cursor(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ):
        """Page 1 emits next_cursor; the sent cursor returns the following row in listing order."""
        sub_id = await _seed_plan_and_subscription(seed_session, test_tenant_id)
        await _seed_payments(seed_session, test_tenant_id, count=3, sub_id=sub_id)

        full = await client.get("/billing/payments", params={"limit": 100})
        assert full.status_code == 200, full.text
        ordered = [row["id"] for row in full.json()["items"]]
        assert len(ordered) == 3, f"Expected the 3 seeded rows in the listing, got {ordered}"

        first = await client.get("/billing/payments", params={"limit": 1})
        assert first.status_code == 200, first.text
        first_body = first.json()
        assert [row["id"] for row in first_body["items"]] == ordered[:1]
        assert isinstance(first_body["next_cursor"], str) and first_body["next_cursor"]
        # cursor = FIRST item's cursor, next_cursor = LAST item's (same row at limit 1)
        assert first_body["cursor"] == encode_cursor(ordered[0])
        assert first_body["next_cursor"] == encode_cursor(ordered[0])

        second = await client.get(
            "/billing/payments",
            params={"limit": 1, "cursor": first_body["next_cursor"]},
        )
        assert second.status_code == 200, second.text
        second_body = second.json()
        assert [row["id"] for row in second_body["items"]] == ordered[1:2]
        # The honored continuation token identified page 1's last row, while
        # this page reports the cursor of ITS OWN first row.
        assert second_body["cursor"] == encode_cursor(second_body["items"][0]["id"])

    async def test_invalid_cursor_returns_422(
        self,
        client: AsyncClient,
    ):
        """A garbage cursor token maps to 422 validation_error, never a 500."""
        response = await client.get(
            "/billing/payments",
            params={"cursor": "garbage!"},
        )
        assert response.status_code == 422, f"Expected 422, got {response.status_code}: {response.text}"
        assert response.json()["error"]["code"] == "validation_error"

    async def test_filtered_total_counts_only_tenant_rows(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
        test_tenant_id_b,
    ):
        """total = COUNT with the listing's conditions (tenant), never cursor-sliced."""
        sub_id = await _seed_plan_and_subscription(seed_session, test_tenant_id)
        await _seed_payments(seed_session, test_tenant_id, count=3, sub_id=sub_id)
        # A foreign tenant's payment must not leak into this listing's total.
        foreign_sub = await _seed_plan_and_subscription(seed_session, test_tenant_id_b)
        await _seed_payments(seed_session, test_tenant_id_b, count=1, sub_id=foreign_sub)

        first = await client.get("/billing/payments", params={"limit": 1})
        assert first.status_code == 200, first.text
        first_body = first.json()
        assert first_body["total"] == 3

        second = await client.get(
            "/billing/payments",
            params={"limit": 1, "cursor": first_body["next_cursor"]},
        )
        second_body = second.json()
        assert second_body["total"] == 3
        assert len(second_body["items"]) == 1
        assert second_body["items"][0]["id"] != first_body["items"][0]["id"]
