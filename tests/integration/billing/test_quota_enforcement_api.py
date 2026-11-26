"""HTTP contract of the quota enforcement path (odd/tasks/quota-enforcement.md T1-T5).

Two real routes are gated, each against the counter of the aggregate it grows
(S1): ``POST /cattle/animals`` counts ``animals`` with ``AnimalUsageCounter``
(not sold animals) and ``POST /auth/invite`` counts ``users`` with
``UserUsageCounter`` (active users). No throwaway probe router is mounted
here — the point of these tests is the production wiring.

Covered contract:

* S1 — the two enforcement points above, on the existing counters.
* S3 — a plan limit answers ``409 quota_exceeded_error`` with the resource,
  the limit and the current usage in the payload (never slowapi's 429).
* S5 — a tenant whose plan cannot be resolved fails closed as
  ``403 plan_required_error``.
* S6 — two concurrent creates cannot both pass the same free slot.
* S7 — ``-1`` is unlimited and does not reject.

Requires a reachable PostgreSQL test database.
"""

import asyncio
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import delete, update

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.infrastructure.persistence.models._plans import Plan as PlanModel
from src.billing.infrastructure.persistence.models._subscriptions import (
    Subscription as SubscriptionModel,
)
from tests.integration.billing.entitlements_seed import (
    seed_tenant_entitlements,
    set_plan_quotas,
)

pytestmark = [pytest.mark.asyncio]

ANIMALS_PATH = "/cattle/animals"
INVITE_PATH = "/auth/invite"

#: Exact S3/S5 message of a tenant whose plan cannot be resolved.
PLAN_AGNOSTIC_MESSAGE = "Esta funcionalidad requiere un plan superior"


def _animal_payload(type_id: str) -> dict[str, object]:
    """A minimal valid ``AnimalCreationSchema`` body."""
    return {
        "type_id": type_id,
        "caravana": f"CAR-{uuid4().hex[:6]}",
        "breed": "Angus",
        "tag": f"TAG-{uuid4().hex[:6]}",
        "date_of_birth": "2023-01-15",
        "initial_weight": 150.0,
        "initial_weight_date": "2023-01-15",
    }


def _invite_payload() -> dict[str, object]:
    """A minimal valid ``InviteSchema`` body (role ≤ the inviter's ADMIN)."""
    return {
        "name": "Invited User",
        "dni": uuid4().hex[:8],
        "email": f"invited-{uuid4().hex[:8]}@example.com",
        "role": "editor",
    }


@pytest_asyncio.fixture(autouse=True)
async def _restore_plan_quotas(seed_session):
    """Clear the quota lists this module writes onto the shared plan rows.

    Plan rows are session-wide, so a test that states a limit must not leak it
    into the rest of the run. The catalog the suite seeds by default carries no
    quotas at all (``upsert_plan``), so ``[]`` is the pre-test state.
    """
    yield
    await seed_session.execute(update(PlanModel).values(quotas=[]))
    await seed_session.commit()


async def _remove_subscription(seed_session, tenant_id) -> None:
    """Drop the tenant's subscription row (the suite-wide seed adds one)."""
    await seed_session.execute(
        delete(SubscriptionModel).where(SubscriptionModel.tenant_id == tenant_id),
    )
    await seed_session.commit()


class TestAnimalCreateQuota:
    """S1/S3: ``POST /cattle/animals`` counts ``animals``."""

    async def test_create_over_the_animals_limit_returns_409(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
        test_animal_type_id: str,
    ) -> None:
        """The second animal of a one-animal plan is rejected as a business 409."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)
        await set_plan_quotas(
            seed_session,
            PlanTypeEntity.PRO,
            [{"name": "animals", "limit": 1, "description": "Un animal"}],
        )

        first = await client.post(ANIMALS_PATH, json=_animal_payload(test_animal_type_id))
        assert first.status_code == 201, first.text

        second = await client.post(ANIMALS_PATH, json=_animal_payload(test_animal_type_id))

        assert second.status_code == 409, second.text
        body = second.json()
        assert body["success"] is False
        assert body["error"]["code"] == "quota_exceeded_error"
        assert body["error"]["message"] == "Cuota 'animals' excedida: 1 en uso, límite 1"

    async def test_create_under_the_animals_limit_returns_201(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
        test_animal_type_id: str,
    ) -> None:
        """PRESERVE: a plan with room keeps creating animals as before."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)
        await set_plan_quotas(
            seed_session,
            PlanTypeEntity.PRO,
            [{"name": "animals", "limit": 5, "description": "Cinco animales"}],
        )

        response = await client.post(ANIMALS_PATH, json=_animal_payload(test_animal_type_id))

        assert response.status_code == 201, response.text

    async def test_unlimited_animals_quota_never_rejects(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
        test_animal_type_id: str,
    ) -> None:
        """S7: ``-1`` is unlimited, so the create path stays open."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.ENTERPRISE)
        await set_plan_quotas(
            seed_session,
            PlanTypeEntity.ENTERPRISE,
            [{"name": "animals", "limit": -1, "description": "Sin límite"}],
        )

        response = await client.post(ANIMALS_PATH, json=_animal_payload(test_animal_type_id))

        assert response.status_code == 201, response.text


class TestInviteQuota:
    """S1/S5: ``POST /auth/invite`` counts ``users`` and fails closed."""

    async def test_invite_over_the_users_limit_returns_409(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """The tenant already has its single active user, so the invite is rejected."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)
        await set_plan_quotas(
            seed_session,
            PlanTypeEntity.PRO,
            [{"name": "users", "limit": 1, "description": "Un usuario"}],
        )

        response = await client.post(INVITE_PATH, json=_invite_payload())

        assert response.status_code == 409, response.text
        body = response.json()
        assert body["error"]["code"] == "quota_exceeded_error"
        assert body["error"]["message"] == "Cuota 'users' excedida: 1 en uso, límite 1"

    async def test_invite_under_the_users_limit_returns_201(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """PRESERVE: a plan with room keeps inviting users as before."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)
        await set_plan_quotas(
            seed_session,
            PlanTypeEntity.PRO,
            [{"name": "users", "limit": 5, "description": "Cinco usuarios"}],
        )

        response = await client.post(INVITE_PATH, json=_invite_payload())

        assert response.status_code == 201, response.text

    async def test_invite_without_a_subscription_returns_403_plan_required(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """S5: no subscription is a 403 ``plan_required_error``, never a 500."""
        await _remove_subscription(seed_session, test_tenant_id)

        response = await client.post(INVITE_PATH, json=_invite_payload())

        assert response.status_code == 403, response.text
        body = response.json()
        assert body["error"]["code"] == "plan_required_error"
        assert body["error"]["message"] == PLAN_AGNOSTIC_MESSAGE
        assert body["error"]["details"] == []


class TestConcurrentCreates:
    """S6: counting and inserting are serialized per ``(tenant, resource)``."""

    async def test_two_concurrent_creates_cannot_both_pass(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
        test_animal_type_id: str,
    ) -> None:
        """One free slot, two simultaneous creates: exactly one wins."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)
        await set_plan_quotas(
            seed_session,
            PlanTypeEntity.PRO,
            [{"name": "animals", "limit": 1, "description": "Un animal"}],
        )

        responses = await asyncio.gather(
            client.post(ANIMALS_PATH, json=_animal_payload(test_animal_type_id)),
            client.post(ANIMALS_PATH, json=_animal_payload(test_animal_type_id)),
        )

        statuses = sorted(response.status_code for response in responses)
        assert statuses == [201, 409], [response.text for response in responses]
