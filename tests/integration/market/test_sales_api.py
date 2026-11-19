"""Integration tests for the /market/sales API endpoint.

Each test runs against a real test database with full stack:
  router → use case → domain service → repository → SQLAlchemy → asyncpg

Fixtures provide:
  - An authenticated test user
  - Existing buyer and animal records for FK constraints
"""

from datetime import date
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.cattle.domain.constants.animal import AnimalStatus
from src.cattle.infrastructure.persistence.models._animal_models import Animal, AnimalProtocols


@pytest_asyncio.fixture()
async def sellable_protocol(
    seed_session: AsyncSession,
    test_animal_id: str,
    test_tenant_id: UUID,
) -> None:
    """Insert a vaccinated, sale-permitted protocol for the test animal.

    The market domain requires a registered protocol (vaccinated +
    sale permission) before an animal can be sold.
    """
    seed_session.add(
        AnimalProtocols(
            tenant_id=test_tenant_id,
            animal_id=UUID(test_animal_id),
            vaccinated=True,
            vaccinated_date=date(2024, 1, 1),
            sale_permission=True,
            sale_permission_date=date(2024, 1, 1),
        )
    )
    await seed_session.commit()


@pytest_asyncio.fixture()
async def sellable_animals(
    seed_session: AsyncSession,
    test_user_id: str,
    test_animal_type_id: str,
    test_tenant_id: UUID,
) -> list[str]:
    """Insert 3 sellable animals (READY status + sellable protocol each).

    An animal can only be sold once: the first sale flips its status, so
    tests that create multiple sales need one animal per sale.
    """
    animal_ids: list[str] = []
    for i in range(3):
        uid = uuid4()
        seed_session.add(
            Animal(
                id=uid,
                user_id=UUID(test_user_id),
                tenant_id=test_tenant_id,
                type_id=UUID(test_animal_type_id),
                caravana=f"CAR-SALE-{uuid4().hex[:6]}-{i}",
                tag=f"TAG-SALE-{uuid4().hex[:6]}-{i}",
                date_of_birth=date(2023, 1, 15),
                initial_weight=150.0,
                initial_weight_date=date(2023, 1, 15),
                last_weight=320.0,
                breed="Angus",
                status=AnimalStatus.READY,
            )
        )
        seed_session.add(
            AnimalProtocols(
                tenant_id=test_tenant_id,
                animal_id=uid,
                vaccinated=True,
                vaccinated_date=date(2024, 1, 1),
                sale_permission=True,
                sale_permission_date=date(2024, 1, 1),
            )
        )
        animal_ids.append(str(uid))
    await seed_session.commit()
    return animal_ids


@pytest.mark.asyncio
class TestCreateSaleIntegration:
    """POST /market/sales — create a new sale."""

    async def test_create_sale_returns_201(
        self,
        client: AsyncClient,
        test_buyer_id: str,
        test_animal_id: str,
        sellable_protocol: None,
    ) -> None:
        """A valid sale creation returns 201 with the created sale data."""
        payload = {
            "animal_id": test_animal_id,
            "buyer_id": test_buyer_id,
            "sale_date": "2024-06-15",
            "price": 1500.00,
            "price_per_kg": 12.50,
            "weight": 120.0,
            "description": "Venta de novillo",
        }

        response = await client.post("/market/sales", json=payload)

        assert response.status_code == 201, f"Expected 201, got {response.status_code}: {response.text}"
        body = response.json()
        assert body["id"] is not None
        # Money fields serialize as string-encoded decimals (pydantic v2).
        assert float(body["price"]) == 1500.00
        assert float(body["weight"]) == 120.0
        assert isinstance(UUID(body["id"]), UUID)

    async def test_create_sale_returns_422_on_empty_payload(
        self,
        client: AsyncClient,
    ) -> None:
        """Missing required fields return 422 validation error."""
        response = await client.post("/market/sales", json={})

        assert response.status_code == 422

    async def test_create_sale_returns_422_on_invalid_types(
        self,
        client: AsyncClient,
        test_buyer_id: str,
        test_animal_id: str,
    ) -> None:
        """Wrong data types (string for float) return 422."""
        payload = {
            "animal_id": test_animal_id,
            "buyer_id": test_buyer_id,
            "sale_date": "not-a-date",
            "price": "not-a-number",
            "price_per_kg": "not-a-number",
            "weight": "not-a-number",
        }

        response = await client.post("/market/sales", json=payload)

        assert response.status_code == 422


@pytest.mark.asyncio
class TestGetSaleIntegration:
    """GET /market/sales/{id} — retrieve a single sale."""

    async def test_get_sale_returns_200(
        self,
        client: AsyncClient,
        test_buyer_id: str,
        test_animal_id: str,
        sellable_protocol: None,
    ) -> None:
        """Returns the sale data when the sale exists."""
        # Create a sale first
        create_resp = await client.post(
            "/market/sales",
            json={
                "animal_id": test_animal_id,
                "buyer_id": test_buyer_id,
                "sale_date": "2024-06-15",
                "price": 1500.00,
                "price_per_kg": 12.50,
                "weight": 120.0,
                "description": "Venta de novillo",
            },
        )
        sale_id = create_resp.json()["id"]

        # Retrieve it
        response = await client.get(f"/market/sales/{sale_id}")

        assert response.status_code == 200
        body = response.json()
        assert body["id"] == sale_id
        assert float(body["price"]) == 1500.00

    async def test_get_nonexistent_sale_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns 404 for a missing sale."""
        from uuid import uuid4

        response = await client.get(f"/market/sales/{uuid4()}")

        assert response.status_code == 404


@pytest.mark.asyncio
class TestListSalesIntegration:
    """GET /market/sales — list sales for the authenticated user."""

    async def test_list_sales_is_empty_initially(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns an empty list when there are no sales for this user."""
        response = await client.get("/market/sales")

        assert response.status_code == 200
        assert response.json() == []

    async def test_list_sales_returns_created_sales(
        self,
        client: AsyncClient,
        test_buyer_id: str,
        sellable_animals: list[str],
    ) -> None:
        """Returns all sales created by the user."""
        for i, animal_id in enumerate(sellable_animals):
            weight = 100.0 + i * 10
            price_per_kg = 10.0 + i
            resp = await client.post(
                "/market/sales",
                json={
                    "animal_id": animal_id,
                    "buyer_id": test_buyer_id,
                    "sale_date": f"2024-0{i + 1}-15",
                    "price": price_per_kg * weight,
                    "price_per_kg": price_per_kg,
                    "weight": weight,
                    "description": f"Venta {i + 1}",
                },
            )
            assert resp.status_code == 201, f"Sale {i + 1} creation failed: {resp.text}"

        response = await client.get("/market/sales")

        assert response.status_code == 200
        sales = response.json()
        assert len(sales) == 3


@pytest.mark.asyncio
class TestDeleteSaleIntegration:
    """DELETE /market/sales/{id} — delete a sale."""

    async def test_delete_sale_returns_204(
        self,
        client: AsyncClient,
        test_buyer_id: str,
        test_animal_id: str,
        sellable_protocol: None,
    ) -> None:
        """Deleting an existing sale returns 204 No Content."""
        create_resp = await client.post(
            "/market/sales",
            json={
                "animal_id": test_animal_id,
                "buyer_id": test_buyer_id,
                "sale_date": "2024-06-15",
                "price": 1500.00,
                "price_per_kg": 12.50,
                "weight": 120.0,
            },
        )
        sale_id = create_resp.json()["id"]

        response = await client.delete(f"/market/sales/{sale_id}")

        assert response.status_code == 204

        # Verify it's gone
        get_resp = await client.get(f"/market/sales/{sale_id}")
        assert get_resp.status_code == 404

    async def test_delete_nonexistent_sale_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Deleting a non-existent sale returns 404."""
        from uuid import uuid4

        response = await client.delete(f"/market/sales/{uuid4()}")

        assert response.status_code == 404
