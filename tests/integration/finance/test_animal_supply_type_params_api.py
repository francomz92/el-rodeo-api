"""Integration tests for the /finance/params/animal-supply-type reference endpoint.

Reference params endpoints are unpaginated projections for form dropdowns.
"""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestListAnimalSupplyTypeParamsIntegration:
    """GET /finance/params/animal-supply-type — unpaginated supply type reference."""

    async def test_returns_projection_list(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns a list (possibly empty) of {id, name} projections."""
        response = await client.get("/finance/params/animal-supply-type")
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
        plain = await client.get("/finance/params/animal-supply-type")
        paginated = await client.get(
            "/finance/params/animal-supply-type",
            params={"limit": 1, "offset": 5, "cursor": "any"},
        )
        assert plain.status_code == paginated.status_code
        assert plain.json() == paginated.json()
