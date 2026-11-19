"""Integration tests for the /finance/purchases API endpoint."""

from collections.abc import AsyncGenerator
from typing import Callable
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.application.pagination.cursor import encode_cursor
from src.finance.domain.constants.animal_supplies import UnitOfMeasurement
from src.finance.infrastructure.persistence.models import (
    AnimalSupply,
    AnimalSupplyType,
    Purchase,
)


@pytest.mark.asyncio
class TestCreatePurchaseIntegration:
    """POST /finance/purchases — create a new purchase."""

    async def test_create_purchase_returns_422_on_empty_payload(
        self,
        client: AsyncClient,
    ) -> None:
        """Missing fields return 422."""
        response = await client.post("/finance/purchases", json={})
        assert response.status_code == 422


@pytest.mark.asyncio
class TestListPurchasesIntegration:
    """GET /finance/purchases — list purchases."""

    async def test_list_purchases_returns_200(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns a CursorPage envelope with items, total, and next_cursor."""
        response = await client.get("/finance/purchases")
        assert response.status_code == 200
        body = response.json()
        assert isinstance(body, dict)
        assert isinstance(body["items"], list)
        assert "total" in body
        assert "next_cursor" in body


@pytest.mark.asyncio
class TestGetPurchaseIntegration:
    """GET /finance/purchases/{id} — retrieve a purchase."""

    async def test_get_nonexistent_purchase_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns 404 for a missing purchase."""
        response = await client.get(f"/finance/purchases/{uuid4()}")
        assert response.status_code == 404


@pytest.mark.asyncio
class TestDeletePurchaseIntegration:
    """DELETE /finance/purchases/{id} — delete a purchase."""

    async def test_delete_nonexistent_purchase_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns 404 for a missing purchase."""
        response = await client.delete(f"/finance/purchases/{uuid4()}")
        assert response.status_code == 404


# ── Cursor pagination fixtures and helpers ─────────────────────────────


@pytest_asyncio.fixture(scope="function")
async def seed_supply(
    seed_session: AsyncSession,
    test_tenant_id: UUID,
    test_user_id: str,
) -> AsyncGenerator[Callable[[], str], None]:
    """Insert an animal supply (and its type) on demand; remove them at teardown.

    Purchases reference supplies with FK RESTRICT, so ``purchases_cleanup``
    depends on this fixture and is therefore torn down first (reverse order).
    """
    type_ids: list[UUID] = []
    supply_ids: list[UUID] = []

    async def create() -> str:
        type_id = uuid4()
        supply_id = uuid4()
        seed_session.add(AnimalSupplyType(id=type_id, name=f"PTYPE-{type_id.hex[:8]}"))
        seed_session.add(
            AnimalSupply(
                id=supply_id,
                tenant_id=test_tenant_id,
                user_id=UUID(test_user_id),
                type_id=type_id,
                name=f"PSUP-{supply_id.hex[:8]}",
                amount=100.0,
                critical_amount=10.0,
                unit_of_measurement=UnitOfMeasurement.KILOGRAMS,
            )
        )
        await seed_session.commit()
        type_ids.append(type_id)
        supply_ids.append(supply_id)
        return str(supply_id)

    yield create

    for supply_id in supply_ids:
        row = await seed_session.get(AnimalSupply, supply_id)
        if row is not None:
            await seed_session.delete(row)
    for type_id in type_ids:
        row = await seed_session.get(AnimalSupplyType, type_id)
        if row is not None:
            await seed_session.delete(row)
    await seed_session.commit()


@pytest_asyncio.fixture(scope="function")
async def purchases_cleanup(
    seed_session: AsyncSession,
    seed_supply: Callable[[], str],
) -> AsyncGenerator[Callable[[str], None], None]:
    """Track purchase ids created by a test and remove them at teardown.

    App (client) requests must stay inside the test body — the per-test
    Redis override makes post-yield HTTP calls race event loops at teardown —
    while raw seed_session cleanup is the suite's established safe pattern.
    The seed_supply dependency pins teardown order: purchases are deleted
    before their supplies (FK RESTRICT).
    """
    _ = seed_supply
    created: list[UUID] = []

    def register(purchase_id: str) -> None:
        created.append(UUID(purchase_id))

    yield register

    for purchase_id in created:
        row = await seed_session.get(Purchase, purchase_id)
        if row is not None:
            await seed_session.delete(row)
    await seed_session.commit()


def _purchase_payload(supply_id: str) -> dict:
    """Valid purchase creation payload for a kilogram supply."""
    return {
        "supply_id": supply_id,
        "amount": 2.0,
        "price": 20.0,
        "purchase_date": "2026-01-15",
        "unit_price": 10.0,
        "unit_of_measurement": "kg",
    }


async def _seed_purchases(
    client: AsyncClient,
    purchases_cleanup: Callable[[str], None],
    supply_ids: list[str],
) -> list[str]:
    """Create one purchase per supply id (repeats allowed) and register them."""
    created: list[str] = []
    for supply_id in supply_ids:
        resp = await client.post("/finance/purchases", json=_purchase_payload(supply_id))
        assert resp.status_code == 201, resp.text
        purchases_cleanup(resp.json()["id"])
        created.append(resp.json()["id"])
    return created


@pytest.mark.asyncio
class TestListPurchasesCursorIntegration:
    """GET /finance/purchases — keyset cursor contract for the FE navigation."""

    async def test_cursor_page_follows_listing_order_and_honors_sent_cursor(
        self,
        client: AsyncClient,
        seed_supply: Callable[[], str],
        purchases_cleanup: Callable[[str], None],
    ) -> None:
        """Page 1 emits next_cursor; the sent cursor returns the following row in listing order."""
        supply_id = await seed_supply()
        created = await _seed_purchases(client, purchases_cleanup, [supply_id] * 3)

        full = await client.get("/finance/purchases", params={"limit": 100})
        assert full.status_code == 200, full.text
        ordered = [row["id"] for row in full.json()["items"] if row["id"] in created]
        assert len(ordered) == 3, f"Expected the 3 seeded rows in the listing, got {ordered}"

        first = await client.get("/finance/purchases", params={"limit": 1})
        assert first.status_code == 200, first.text
        first_body = first.json()
        assert [row["id"] for row in first_body["items"]] == ordered[:1]
        assert isinstance(first_body["next_cursor"], str) and first_body["next_cursor"]
        # cursor = FIRST item's cursor, next_cursor = LAST item's (same row at limit 1)
        assert first_body["cursor"] == encode_cursor(ordered[0])
        assert first_body["next_cursor"] == encode_cursor(ordered[0])

        second = await client.get(
            "/finance/purchases",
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
    ) -> None:
        """A garbage cursor token maps to 422 validation_error, never a 500."""
        response = await client.get(
            "/finance/purchases",
            params={"cursor": "garbage!"},
        )
        assert response.status_code == 422, f"Expected 422, got {response.status_code}: {response.text}"
        assert response.json()["error"]["code"] == "validation_error"

    async def test_filtered_total_counts_only_matches(
        self,
        client: AsyncClient,
        seed_supply: Callable[[], str],
        purchases_cleanup: Callable[[str], None],
    ) -> None:
        """total equals the COUNT with the same filters as the listing."""
        supply_a = await seed_supply()
        supply_b = await seed_supply()
        await _seed_purchases(client, purchases_cleanup, [supply_a, supply_a, supply_b])

        filtered = await client.get(
            "/finance/purchases",
            params={"limit": 10, "supply_id": supply_a},
        )
        assert filtered.status_code == 200, filtered.text
        assert filtered.json()["total"] == 2

        other = await client.get(
            "/finance/purchases",
            params={"limit": 10, "supply_id": supply_b},
        )
        assert other.json()["total"] == 1

        unfiltered = await client.get("/finance/purchases", params={"limit": 10})
        assert unfiltered.json()["total"] >= 3

    async def test_response_envelope_keys(
        self,
        client: AsyncClient,
    ) -> None:
        """The list endpoint always answers the exact CursorPage envelope."""
        response = await client.get("/finance/purchases", params={"limit": 1})
        assert response.status_code == 200
        assert set(response.json().keys()) == {"items", "cursor", "next_cursor", "total", "has_next"}
