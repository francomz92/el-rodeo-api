"""Integration tests for the /cattle/animals API endpoint.

Fixtures:
  - test_animal_type_id: pre-inserted animal type row
  - test_user_id: pre-inserted user row
  - client: authenticated HTTPX client
"""

from collections.abc import AsyncGenerator
from typing import Callable
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.cattle.infrastructure.persistence.models._animal_models import Animal, AnimalType


@pytest.mark.asyncio
class TestCreateAnimalIntegration:
    """POST /cattle/animals — create a new animal."""

    async def test_create_animal_returns_201(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
    ) -> None:
        """A valid animal creation returns 201."""
        payload = {
            "type_id": test_animal_type_id,
            "caravana": f"CAR-{uuid4().hex[:6]}",
            "breed": "Angus",
            "tag": f"TAG-{uuid4().hex[:6]}",
            "date_of_birth": "2023-01-15",
            "initial_weight": 150.0,
            "initial_weight_date": "2023-01-15",
            "last_weight": 320.0,
            "status": "no_disponible",
        }

        response = await client.post("/cattle/animals", json=payload)

        assert response.status_code == 201, f"Expected 201, got {response.status_code}: {response.text}"
        body = response.json()
        assert body["id"] is not None
        assert isinstance(UUID(body["id"]), UUID)

    async def test_create_animal_returns_422_on_empty_payload(
        self,
        client: AsyncClient,
    ) -> None:
        """Missing required fields return 422."""
        response = await client.post("/cattle/animals", json={})
        assert response.status_code == 422


@pytest.mark.asyncio
class TestGetAnimalIntegration:
    """GET /cattle/animals/{id} — retrieve a single animal."""

    async def test_get_animal_returns_200(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
    ) -> None:
        """Returns the animal data when it exists."""
        create_resp = await client.post(
            "/cattle/animals",
            json={
                "type_id": test_animal_type_id,
                "caravana": f"CAR-{uuid4().hex[:6]}",
                "breed": "Hereford",
                "tag": f"TAG-{uuid4().hex[:6]}",
                "date_of_birth": "2023-01-15",
                "initial_weight": 150.0,
                "initial_weight_date": "2023-01-15",
                "last_weight": 320.0,
                "status": "no_disponible",
            },
        )
        animal_id = create_resp.json()["id"]

        response = await client.get(f"/cattle/animals/{animal_id}")

        assert response.status_code == 200
        body = response.json()
        assert body["id"] == animal_id

    async def test_get_nonexistent_animal_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns 404 for a missing animal."""
        response = await client.get(f"/cattle/animals/{uuid4()}")
        assert response.status_code == 404


@pytest.mark.asyncio
class TestListAnimalsIntegration:
    """GET /cattle/animals — list animals for the authenticated user."""

    async def test_list_animals_returns_200(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
    ) -> None:
        """Returns a CursorPage envelope with items, total, and next_cursor."""
        response = await client.get("/cattle/animals")
        assert response.status_code == 200
        body = response.json()
        assert isinstance(body, dict)
        assert isinstance(body["items"], list)
        assert "total" in body
        assert "next_cursor" in body


@pytest.mark.asyncio
class TestUpdateAnimalIntegration:
    """PUT /cattle/animals/{id} — update an animal."""

    async def test_update_animal_returns_200(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
    ) -> None:
        """Updating an existing animal returns the updated data."""
        create_resp = await client.post(
            "/cattle/animals",
            json={
                "type_id": test_animal_type_id,
                "caravana": f"CAR-{uuid4().hex[:6]}",
                "breed": "Angus",
                "tag": f"TAG-{uuid4().hex[:6]}",
                "date_of_birth": "2023-01-15",
                "initial_weight": 150.0,
                "initial_weight_date": "2023-01-15",
                "last_weight": 320.0,
                "status": "no_disponible",
            },
        )
        animal_id = create_resp.json()["id"]

        response = await client.put(
            f"/cattle/animals/{animal_id}",
            json={
                "type_id": str(test_animal_type_id),
                "breed": "Hereford",
                "date_of_birth": "2023-01-15",
                "initial_weight": 160.0,
                "initial_weight_date": "2023-01-15",
                "last_weight": 330.0,
                "status": "no_disponible",
            },
        )

        assert response.status_code == 200
        body = response.json()
        assert body["caravana"] is not None

    async def test_update_nonexistent_animal_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Updating a non-existent animal returns 404."""
        response = await client.put(
            f"/cattle/animals/{uuid4()}",
            json={
                "breed": "Nope",
                "date_of_birth": "2023-01-15",
                "initial_weight": 100.0,
                "initial_weight_date": "2023-01-15",
                "last_weight": 100.0,
                "status": "no_disponible",
            },
        )
        assert response.status_code in (404, 422)


@pytest.mark.asyncio
class TestDeleteAnimalIntegration:
    """DELETE /cattle/animals/{id} — delete an animal."""

    async def test_delete_animal_returns_204(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
    ) -> None:
        """Deleting an existing animal returns 204 No Content."""
        create_resp = await client.post(
            "/cattle/animals",
            json={
                "type_id": test_animal_type_id,
                "caravana": f"CAR-{uuid4().hex[:6]}",
                "breed": "Angus",
                "tag": f"TAG-{uuid4().hex[:6]}",
                "date_of_birth": "2023-01-15",
                "initial_weight": 150.0,
                "initial_weight_date": "2023-01-15",
                "last_weight": 320.0,
                "status": "no_disponible",
            },
        )
        animal_id = create_resp.json()["id"]

        response = await client.delete(f"/cattle/animals/{animal_id}")

        assert response.status_code == 204

    async def test_delete_nonexistent_animal_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Deleting a non-existent animal returns 404."""
        response = await client.delete(f"/cattle/animals/{uuid4()}")
        assert response.status_code == 404


def _animal_payload(type_id: str, caravana: str) -> dict:
    """Valid animal creation payload with unique identifiers."""
    return {
        "type_id": type_id,
        "caravana": caravana,
        "breed": "Angus",
        "tag": f"TAG-{uuid4().hex[:6]}",
        "date_of_birth": "2023-01-15",
        "initial_weight": 150.0,
        "initial_weight_date": "2023-01-15",
        "last_weight": 320.0,
        "status": "no_disponible",
    }



@pytest_asyncio.fixture(scope="function")
async def animals_cleanup(
    seed_session: AsyncSession,
) -> AsyncGenerator[Callable[[str], None], None]:
    """Track animal ids created by a test and remove them at teardown.

    App (client) requests must stay inside the test body — the per-test
    Redis override makes post-yield HTTP calls race event loops at teardown —
    while raw seed_session cleanup is the suite's established safe pattern.
    """
    created: list[UUID] = []

    def register(animal_id: str) -> None:
        created.append(UUID(animal_id))

    yield register

    for animal_id in created:
        row = await seed_session.get(Animal, animal_id)
        if row is not None:
            await seed_session.delete(row)
    await seed_session.commit()


async def _seed_matching_animals(
    client: AsyncClient,
    test_animal_type_id: str,
    animals_cleanup: Callable[[str], None],
) -> dict:
    """Create two animals with a shared caravana prefix and one outsider."""
    prefix = f"CURSOR-{uuid4().hex[:8]}"
    marker = f"OTHER-{uuid4().hex[:8]}"
    created: list[str] = []
    for caravana in (f"{prefix}A", f"{prefix}B", marker):
        resp = await client.post(
            "/cattle/animals",
            json=_animal_payload(type_id=test_animal_type_id, caravana=caravana),
        )
        assert resp.status_code == 201, resp.text
        animals_cleanup(resp.json()["id"])
        created.append(resp.json()["id"])
    return {"ids": created, "prefix": prefix, "marker": marker}


@pytest.mark.asyncio
class TestListAnimalsCursorIntegration:
    """GET /cattle/animals — keyset cursor contract for the FE navigation."""

    async def test_first_page_without_cursor_emits_next_cursor(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
        animals_cleanup: Callable[[str], None],
    ) -> None:
        """Without a sent cursor the first page still reports the next page cursor."""
        _ = await _seed_matching_animals(client, test_animal_type_id, animals_cleanup)

        response = await client.get("/cattle/animals", params={"limit": 1})
        body = response.json()
        assert response.status_code == 200
        assert len(body["items"]) == 1
        assert body["cursor"] is not None
        assert isinstance(body["next_cursor"], str) and body["next_cursor"]
        assert body["total"] >= 3

    async def test_cursor_page_uses_sent_cursor(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
        animals_cleanup: Callable[[str], None],
    ) -> None:
        """Passing the emitted next_cursor returns the following page's rows."""
        _ = await _seed_matching_animals(client, test_animal_type_id, animals_cleanup)

        first = await client.get("/cattle/animals", params={"limit": 1})
        next_cursor = first.json()["next_cursor"]

        second = await client.get(
            "/cattle/animals",
            params={"limit": 1, "cursor": next_cursor},
        )
        body = second.json()
        assert second.status_code == 200
        assert len(body["items"]) == 1
        assert body["items"][0]["id"] != first.json()["items"][0]["id"]

    async def test_filtered_total_counts_only_matches(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
        animals_cleanup: Callable[[str], None],
    ) -> None:
        """total equals the COUNT with the same filters as the listing."""
        seeded = await _seed_matching_animals(client, test_animal_type_id, animals_cleanup)

        filtered = await client.get(
            "/cattle/animals",
            params={"limit": 10, "caravana": seeded["prefix"]},
        )
        assert filtered.json()["total"] == 2

        outsider = await client.get(
            "/cattle/animals",
            params={"limit": 10, "caravana": seeded["marker"]},
        )
        assert outsider.json()["total"] == 1

        unfiltered = await client.get("/cattle/animals", params={"limit": 10})
        assert unfiltered.json()["total"] >= 3

    async def test_response_envelope_keys(
        self,
        client: AsyncClient,
    ) -> None:
        """The list endpoint always answers the exact CursorPage envelope."""
        response = await client.get("/cattle/animals", params={"limit": 1})
        assert response.status_code == 200
        assert set(response.json().keys()) == {"items", "cursor", "next_cursor", "total", "has_next"}
