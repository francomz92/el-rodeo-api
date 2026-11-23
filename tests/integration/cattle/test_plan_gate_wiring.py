"""End-to-end wiring of the plan gate on the cattle router (T5 / S1 S2 S8).

The gate is attached per module as explicit FastAPI dependencies: the router
carries ``cattle.read``, every unsafe endpoint carries ``cattle.write``. These
tests prove that wiring over HTTP and nothing else — a READ path and a WRITE
path, each allowed by one plan and denied by another.
"""

from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient

from src.billing.domain.constants.plans import PlanTypeEntity
from tests.integration.billing.entitlements_seed import (
    plan_features,
    seed_tenant_entitlements,
    set_plan_features,
    upsert_plan,
)

pytestmark = [pytest.mark.asyncio]

ANIMALS_PATH = "/cattle/animals"


def _features_without(plan_type: PlanTypeEntity, *disabled_keys: str) -> list[dict[str, object]]:
    """Return ``plan_type``'s catalog with ``disabled_keys`` switched off."""
    return [
        {
            "name": feature["name"],
            "enabled": feature["enabled"] and feature["name"] not in disabled_keys,
        }
        for feature in plan_features(plan_type)
    ]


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


@pytest_asyncio.fixture(autouse=True)
async def _restore_plan_catalog(seed_session):
    """Put the catalog rows back after a test rewrites them.

    Plans are session-wide rows, so a test that switches a feature off must
    not leak that edit into the rest of the run (nor into the billing suites
    that read the same rows).
    """
    yield
    for plan_type in PlanTypeEntity:
        await upsert_plan(seed_session, plan_type)


class TestCattleReadGate:
    """Router-level ``cattle.read``."""

    async def test_free_plan_can_list_animals(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """S1: FREE grants cattle.read, so the router-level gate serves the list."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.FREE)

        response = await client.get(ANIMALS_PATH)

        assert response.status_code == 200, response.text
        assert response.json()["total"] == 0

    async def test_plan_without_cattle_read_is_denied(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
    ) -> None:
        """S2/S8: the router-level gate denies a plan that does not grant cattle.read."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.FREE)
        await set_plan_features(
            seed_session,
            PlanTypeEntity.FREE,
            _features_without(PlanTypeEntity.FREE, "cattle.read"),
        )

        response = await client.get(ANIMALS_PATH)

        assert response.status_code == 403
        body = response.json()
        assert body["success"] is False
        assert body["error"]["code"] == "plan_required_error"
        assert body["error"]["message"] == "Esta funcionalidad requiere el plan PRO"
        assert body["error"]["details"] == [
            {"field": "plan_type", "message": "actual: free, requerido: pro"},
        ]


class TestCattleWriteGate:
    """Endpoint-level ``cattle.write`` on POST/PUT/PATCH/DELETE."""

    async def test_free_plan_can_create_an_animal(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
        test_animal_type_id: str,
    ) -> None:
        """S1: FREE grants cattle.write, so POST reaches the use case."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.FREE)

        response = await client.post(ANIMALS_PATH, json=_animal_payload(test_animal_type_id))

        assert response.status_code == 201, response.text
        assert response.json()["caravana"]

    async def test_plan_without_cattle_write_is_denied_and_stores_nothing(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id,
        test_animal_type_id: str,
    ) -> None:
        """S2/S8: the endpoint-level gate rejects a read-only plan (S9-style denial)."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.FREE)
        await set_plan_features(
            seed_session,
            PlanTypeEntity.FREE,
            _features_without(PlanTypeEntity.FREE, "cattle.write"),
        )

        response = await client.post(ANIMALS_PATH, json=_animal_payload(test_animal_type_id))

        assert response.status_code == 403
        body = response.json()
        assert body["success"] is False
        assert body["error"]["code"] == "plan_required_error"
        assert body["error"]["message"] == "Esta funcionalidad requiere el plan PRO"
        assert body["error"]["details"] == [
            {"field": "plan_type", "message": "actual: free, requerido: pro"},
        ]

        # The rejected write must leave the resource untouched.
        listing = await client.get(ANIMALS_PATH)
        assert listing.status_code == 200
        assert listing.json()["total"] == 0
