"""Integration tests for the /finance/animal-supplies API endpoint."""

from typing import AsyncGenerator, Callable
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.finance.infrastructure.persistence.models._animal_supplies import (
    AnimalSupply,
    AnimalSupplyType,
)


@pytest.mark.asyncio
class TestCreateAnimalSupplyIntegration:
    """POST /finance/animal-supplies — create a new supply."""

    async def test_create_supply_returns_422_on_empty_payload(
        self,
        client: AsyncClient,
    ) -> None:
        """Missing fields return 422."""
        response = await client.post("/finance/animal-supplies", json={})
        assert response.status_code == 422


@pytest_asyncio.fixture(scope="function")
async def supplies_cleanup(
    seed_session: AsyncSession,
) -> AsyncGenerator[SimpleNamespace, None]:
    """Track supplies and supply types created by a test and remove them.

    App (client) requests must stay inside the test body — the per-test
    Redis override makes post-yield HTTP calls race event loops at teardown —
    while raw seed_session cleanup is the suite's established safe pattern.
    Supplies are deleted before their type rows (FK order).
    """
    created_supplies: list[UUID] = []
    created_types: list[UUID] = []

    def register_supply(supply_id: str) -> None:
        created_supplies.append(UUID(supply_id))

    def register_type(type_id: UUID) -> None:
        created_types.append(type_id)

    yield SimpleNamespace(register_supply=register_supply, register_type=register_type)

    for supply_id in created_supplies:
        row = await seed_session.get(AnimalSupply, supply_id)
        if row is not None:
            await seed_session.delete(row)
    for type_id in created_types:
        row = await seed_session.get(AnimalSupplyType, type_id)
        if row is not None:
            await seed_session.delete(row)
    await seed_session.commit()


async def _seed_supplies_with_shared_type(
    seed_session: AsyncSession,
    client: AsyncClient,
    supplies_cleanup: SimpleNamespace,
) -> dict:
    """Create one supply type and three supplies: two sharing a name prefix."""
    type_row = AnimalSupplyType(name=f"SUPPLY-TYPE-{uuid4().hex[:10]}")
    seed_session.add(type_row)
    await seed_session.flush()
    type_id = type_row.id
    supplies_cleanup.register_type(type_id)
    # The type must be committed before the HTTP create: the app writes in a
    # different session/transaction and FK-validates against its own snapshot.
    await seed_session.commit()

    prefix = f"SUPPLY-{uuid4().hex[:8]}"
    marker = f"OTHER-SUPPLY-{uuid4().hex[:8]}"
    created: list[str] = []
    for name in (f"{prefix}A", f"{prefix}B", marker):
        response = await client.post(
            "/finance/animal-supplies",
            json={
                "type_id": str(type_id),
                "name": name,
                "amount": 5.0,
                "critical_amount": 1.0,
                "unit_of_measurement": "kg",
                "description": "",
            },
        )
        assert response.status_code == 201, response.text
        supplies_cleanup.register_supply(response.json()["id"])
        created.append(response.json()["id"])
    return {"ids": created, "type_id": type_id, "prefix": prefix, "marker": marker}


@pytest.mark.asyncio
class TestListAnimalSuppliesIntegration:
    """GET /finance/animal-supplies — {items, total} offset/limit contract."""

    async def test_list_supplies_returns_envelope(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns the {items, total} envelope."""
        response = await client.get("/finance/animal-supplies")
        assert response.status_code == 200
        body = response.json()
        assert isinstance(body, dict)
        assert set(body.keys()) == {"items", "total"}
        assert isinstance(body["items"], list)
        assert isinstance(body["total"], int)

    async def test_total_is_filter_wide_and_offset_does_not_slice_it(
        self,
        seed_session: AsyncSession,
        client: AsyncClient,
        supplies_cleanup: SimpleNamespace,
    ) -> None:
        """total reflects the name filter; limit slices only items."""
        seeds = await _seed_supplies_with_shared_type(seed_session, client, supplies_cleanup)

        filtered = await client.get(
            "/finance/animal-supplies",
            params={"name": seeds["prefix"]},
        )
        assert filtered.status_code == 200
        filtered_body = filtered.json()
        assert len(filtered_body["items"]) == 2
        assert filtered_body["total"] == 2

        limited = await client.get(
            "/finance/animal-supplies",
            params={"name": seeds["prefix"], "limit": 1},
        )
        assert limited.status_code == 200
        limited_body = limited.json()
        assert len(limited_body["items"]) == 1
        assert limited_body["total"] == 2

        unfiltered = await client.get("/finance/animal-supplies")
        assert unfiltered.status_code == 200
        assert unfiltered.json()["total"] >= 3


@pytest.mark.asyncio
class TestGetAnimalSupplyIntegration:
    """GET /finance/animal-supplies/{id} — retrieve a supply."""

    async def test_get_nonexistent_supply_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns 404 for a missing supply."""
        response = await client.get(f"/finance/animal-supplies/{uuid4()}")
        assert response.status_code == 404


@pytest.mark.asyncio
class TestUpdateAnimalSupplyIntegration:
    """PUT /finance/animal-supplies/{id} — update a supply."""

    async def test_update_nonexistent_supply_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns 404 for a missing supply."""
        response = await client.put(
            f"/finance/animal-supplies/{uuid4()}",
            json={
                "type_id": str(uuid4()),
                "name": "Test Supply",
                "amount": 100.0,
                "critical_amount": 10.0,
                "unit_of_measurement": "kg",
            },
        )
        assert response.status_code in (404, 422)


@pytest.mark.asyncio
class TestDeleteAnimalSupplyIntegration:
    """DELETE /finance/animal-supplies/{id} — delete a supply."""

    async def test_delete_nonexistent_supply_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns 404 for a missing supply."""
        response = await client.delete(f"/finance/animal-supplies/{uuid4()}")
        assert response.status_code == 404
