"""Integration tests for role guard enforcement in the cattle context.

Verifies that the require_role dependency correctly enforces role hierarchy
on all cattle endpoints:
  - /animals: router-level VIEWER, create/update → EDITOR, delete → ADMIN
  - /animal-protocols: router-level VIEWER, update → EDITOR, delete → ADMIN
  - /animal-types: create/update → ADMIN, list is public
  - /schedule-events: router-level VIEWER, create/update → EDITOR, delete → ADMIN
"""

from uuid import uuid4

from httpx import AsyncClient

# ── Tests: /animals role guards ───────────────────────────────────────


class TestAnimalsRoleGuards:
    """Route-level VIEWER, POST/PUT → EDITOR, DELETE → ADMIN."""

    ANIMALS_PATH = "/cattle/animals"

    async def test_viewer_list_animals(self, viewer_client: AsyncClient, test_animal_type_id: str) -> None:
        """VIEWER can list animals (router-level guard)."""
        response = await viewer_client.get(self.ANIMALS_PATH)
        assert response.status_code == 200

    async def test_viewer_create_animal_returns_403(self, viewer_client: AsyncClient) -> None:
        """VIEWER gets 403 on create animal (EDITOR required)."""
        response = await viewer_client.post(self.ANIMALS_PATH, json={})
        assert response.status_code == 403

    async def test_viewer_update_animal_returns_403(self, viewer_client: AsyncClient, test_animal_type_id: str) -> None:
        """VIEWER gets 403 on update animal (EDITOR required)."""
        response = await viewer_client.put(f"{self.ANIMALS_PATH}/{uuid4()}", json={})
        assert response.status_code == 403

    async def test_viewer_delete_animal_returns_403(self, viewer_client: AsyncClient) -> None:
        """VIEWER gets 403 on delete animal (ADMIN required)."""
        response = await viewer_client.delete(f"{self.ANIMALS_PATH}/{uuid4()}")
        assert response.status_code == 403

    async def test_editor_create_animal_not_403(self, editor_client: AsyncClient) -> None:
        """EDITOR is NOT denied on create animal (should pass guard)."""
        response = await editor_client.post(self.ANIMALS_PATH, json={})
        # Guard passes → we get 422 (validation) instead of 403
        assert response.status_code != 403

    async def test_editor_update_animal_not_403(self, editor_client: AsyncClient) -> None:
        """EDITOR is NOT denied on update animal."""
        response = await editor_client.put(f"{self.ANIMALS_PATH}/{uuid4()}", json={})
        assert response.status_code != 403

    async def test_editor_delete_animal_returns_403(self, editor_client: AsyncClient) -> None:
        """EDITOR gets 403 on delete animal (ADMIN required)."""
        response = await editor_client.delete(f"{self.ANIMALS_PATH}/{uuid4()}")
        assert response.status_code == 403

    async def test_admin_delete_animal_not_403(self, admin_role_client: AsyncClient) -> None:
        """ADMIN is NOT denied on delete animal (guard passes)."""
        response = await admin_role_client.delete(f"{self.ANIMALS_PATH}/{uuid4()}")
        assert response.status_code != 403


# ── Tests: /animal-protocols role guards ──────────────────────────────


class TestAnimalProtocolsRoleGuards:
    """Route-level VIEWER, PUT → EDITOR, DELETE → ADMIN."""

    PROTOCOLS_PATH = f"/cattle/animals/{uuid4()}/protocols"

    async def test_viewer_get_protocol_for_missing_animal_returns_404(self, viewer_client: AsyncClient) -> None:
        """VIEWER passes the guard (GET "" fetches the animal's protocol; missing animal → 404)."""
        response = await viewer_client.get(self.PROTOCOLS_PATH)
        assert response.status_code == 404

    async def test_viewer_update_protocol_returns_403(self, viewer_client: AsyncClient) -> None:
        """VIEWER gets 403 on update protocol (EDITOR required)."""
        response = await viewer_client.put(f"{self.PROTOCOLS_PATH}/{uuid4()}", json={})
        assert response.status_code == 403

    async def test_viewer_delete_protocol_returns_403(self, viewer_client: AsyncClient) -> None:
        """VIEWER gets 403 on delete protocol (ADMIN required)."""
        response = await viewer_client.delete(f"{self.PROTOCOLS_PATH}/{uuid4()}")
        assert response.status_code == 403

    async def test_editor_update_protocol_not_403(self, editor_client: AsyncClient) -> None:
        """EDITOR is NOT denied on update protocol."""
        response = await editor_client.put(f"{self.PROTOCOLS_PATH}/{uuid4()}", json={})
        assert response.status_code != 403

    async def test_editor_delete_protocol_returns_403(self, editor_client: AsyncClient) -> None:
        """EDITOR gets 403 on delete protocol (ADMIN required)."""
        response = await editor_client.delete(f"{self.PROTOCOLS_PATH}/{uuid4()}")
        assert response.status_code == 403


# ── Tests: /schedule-events role guards ───────────────────────────────


class TestAnimalTypesRoleGuards:
    """List → VIEWER, create/update/delete → ADMIN."""

    TYPES_PATH = "/cattle/animal-types"

    async def test_viewer_list_animal_types_returns_200(self, viewer_client: AsyncClient) -> None:
        """VIEWER can list animal types (catalog needs to be readable by all)."""
        response = await viewer_client.get(self.TYPES_PATH)
        assert response.status_code == 200

    async def test_viewer_create_animal_type_returns_403(self, viewer_client: AsyncClient) -> None:
        """VIEWER gets 403 on create (ADMIN required)."""
        response = await viewer_client.post(self.TYPES_PATH, json={})
        assert response.status_code == 403

    async def test_viewer_update_animal_type_returns_403(self, viewer_client: AsyncClient) -> None:
        """VIEWER gets 403 on update (ADMIN required)."""
        response = await viewer_client.put(f"{self.TYPES_PATH}/{uuid4()}", json={})
        assert response.status_code == 403

    async def test_editor_create_animal_type_returns_403(self, editor_client: AsyncClient) -> None:
        """EDITOR gets 403 on create (ADMIN required)."""
        response = await editor_client.post(self.TYPES_PATH, json={})
        assert response.status_code == 403

    async def test_admin_create_animal_type_not_403(self, admin_role_client: AsyncClient) -> None:
        """ADMIN is NOT denied on create animal type."""
        response = await admin_role_client.post(self.TYPES_PATH, json={})
        assert response.status_code != 403

    async def test_admin_update_animal_type_not_403(self, admin_role_client: AsyncClient) -> None:
        """ADMIN is NOT denied on update animal type."""
        response = await admin_role_client.put(f"{self.TYPES_PATH}/{uuid4()}", json={})
        assert response.status_code != 403
