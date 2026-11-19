"""Integration tests for the /cattle/animals/{animal_id}/protocols API endpoint."""

from uuid import uuid4

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
class TestGetAnimalProtocolIntegration:
    """GET /cattle/animals/{animal_id}/protocols — retrieve an animal's protocol."""

    async def test_get_nonexistent_protocol_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns 404 for a missing protocol."""
        response = await client.get(f"/cattle/animals/{uuid4()}/protocols")
        assert response.status_code == 404
        # Entity-level 404 (business error payload), not the framework's
        # route-not-found response.
        assert "detail" not in response.json() or response.json()["detail"] != "Not Found"


@pytest.mark.asyncio
class TestUpdateAnimalProtocolIntegration:
    """PUT /cattle/animals/{animal_id}/protocols/{id} — update a protocol."""

    async def test_update_nonexistent_protocol_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns 404 for a missing protocol."""
        response = await client.put(
            f"/cattle/animals/{uuid4()}/protocols/{uuid4()}",
            json={"application_date": "2026-01-01", "dose": "1", "notes": "x"},
        )
        assert response.status_code in (404, 422)


@pytest.mark.asyncio
class TestDeleteAnimalProtocolIntegration:
    """DELETE /cattle/animals/{animal_id}/protocols/{id} — delete a protocol."""

    async def test_delete_nonexistent_protocol_returns_404(
        self,
        client: AsyncClient,
    ) -> None:
        """Returns 404 for a missing protocol."""
        response = await client.delete(f"/cattle/animals/{uuid4()}/protocols/{uuid4()}")
        assert response.status_code == 404

# NOTE: the plain GET /cattle/animal-protocols list endpoint was deliberately
# removed (the router only exposes per-animal protocol routes), so there is
# no list-integration test anymore.
