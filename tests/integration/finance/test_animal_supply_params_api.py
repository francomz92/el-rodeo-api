"""Integration tests for the /finance/params/animal-supply reference endpoint.

Reference params endpoints are unpaginated projections for form dropdowns.
The feed follows the sibling /finance/animal-supplies list semantics
(tenant-scoped reads of the current user's supplies).
"""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestListAnimalSupplyParamsIntegration:
    """GET /finance/params/animal-supply — unpaginated supply reference."""

    async def test_returns_projection_list(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns a list (possibly empty) of {id, name, unit_of_measurement}."""
        response = await client.get("/finance/params/animal-supply")
        assert response.status_code in (200, 403)
        if response.status_code == 200:
            data = response.json()
            assert isinstance(data, list)
            for item in data:
                assert set(item.keys()) == {"id", "name", "unit_of_measurement"}

    async def test_ignores_pagination_params(
        self,
        client: AsyncClient,
    ) -> None:
        """Sent pagination params must not change the payload."""
        plain = await client.get("/finance/params/animal-supply")
        paginated = await client.get(
            "/finance/params/animal-supply",
            params={"limit": 1, "offset": 5, "cursor": "any"},
        )
        assert plain.status_code == paginated.status_code
        assert plain.json() == paginated.json()
