"""Integration tests for the /cattle/params/animal-type reference endpoint.

Reference params endpoints are unpaginated projections for form dropdowns.
"""

from collections.abc import AsyncGenerator
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.cattle.infrastructure.persistence.models._animal_models import AnimalType


@pytest_asyncio.fixture(scope="function")
async def transient_animal_type_id(
    seed_session: AsyncSession,
) -> AsyncGenerator[str, None]:
    """Seed one distinctive animal type for the response, and remove it after.

    The suite does not truncate the DB between tests, and the create-endpoint
    tests rely on a quiet table (their duplicated-name check uses icontains,
    which matches every row when the sent name is empty). Deleting the seeded
    row on teardown restores the state those tests expect.
    """
    uid = uuid4()
    seed_session.add(AnimalType(id=uid, name=f"ParamsRef-{uid.hex[:8]}"))
    await seed_session.commit()
    yield str(uid)

    row = await seed_session.get(AnimalType, uid)
    if row is not None:
        await seed_session.delete(row)
        await seed_session.commit()


@pytest.mark.asyncio
class TestListAnimalTypeParamsIntegration:
    """GET /cattle/params/animal-type — unpaginated animal type reference."""

    async def test_returns_projection_list(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns a list (possibly empty) of {id, name} projections."""
        response = await client.get("/cattle/params/animal-type")
        assert response.status_code in (200, 403)
        if response.status_code == 200:
            data = response.json()
            assert isinstance(data, list)
            for item in data:
                assert set(item.keys()) == {"id", "name"}

    async def test_ignores_pagination_params(
        self,
        client: AsyncClient,
    ) -> None:
        """Sent pagination params must not change the payload."""
        plain = await client.get("/cattle/params/animal-type")
        paginated = await client.get(
            "/cattle/params/animal-type",
            params={"limit": 1, "offset": 5, "cursor": "any"},
        )
        assert plain.status_code == paginated.status_code
        assert plain.json() == paginated.json()

    async def test_seeded_type_is_not_truncated(
        self,
        client: AsyncClient,
        transient_animal_type_id: str,
    ) -> None:
        """A seeded type is always present, even when limit=1 is sent."""
        response = await client.get(
            "/cattle/params/animal-type",
            params={"limit": 1},
        )
        assert response.status_code == 200
        ids = [item["id"] for item in response.json()]
        assert transient_animal_type_id in ids
