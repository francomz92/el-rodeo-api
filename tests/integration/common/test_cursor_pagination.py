"""Integration tests for cursor-based pagination.

Tests both the cattle animals and auth users endpoints.
Verifies cursor pagination gives correct results AND old offset/limit still works.
"""

import base64
import json
import warnings
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.infrastructure.persistence.models._user_models import User
from src.common.application.pagination.cursor import InvalidCursorError
from src.common.infrastructure.adapters.http.output.cursor_page import (
    decode_cursor,
    encode_cursor,
)


def _raw_cursor(payload: object) -> str:
    """Encode an arbitrary JSON payload as a cursor token (bypasses encode_cursor)."""
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()

# ── CursorPage unit helpers ──────────────────────────────────────────


class TestCursorHelpers:
    """Unit tests for cursor encode/decode."""

    def test_encode_decode_roundtrip(self) -> None:
        """Base64 encode/decode roundtrip preserves id and sort_value."""
        cursor = encode_cursor(id="abc-123", sort_value="def-456")
        decoded = decode_cursor(cursor)
        assert decoded["id"] == "abc-123"
        assert decoded["sort_value"] == "def-456"

    def test_encode_without_sort_value(self) -> None:
        """Without sort_value, id is used for both."""
        cursor = encode_cursor(id="abc-123")
        decoded = decode_cursor(cursor)
        assert decoded["id"] == "abc-123"
        assert decoded["sort_value"] == "abc-123"

    def test_decode_invalid_token_raises(self) -> None:
        """Malformed cursor raises InvalidCursorError (→ HTTP 422)."""
        with pytest.raises(InvalidCursorError, match="cursor no válido"):
            decode_cursor("not-base64!!!")

    def test_decode_non_object_json_raises(self) -> None:
        """Valid base64 that decodes to non-object JSON raises InvalidCursorError."""
        cursor = base64.urlsafe_b64encode(b"[1, 2, 3]").decode()
        with pytest.raises(InvalidCursorError, match="cursor no válido"):
            decode_cursor(cursor)

    def test_decode_missing_id_raises(self) -> None:
        """A JSON object without string id/sort_value keys raises InvalidCursorError."""
        cursor = _raw_cursor({"sort_value": "abc"})
        with pytest.raises(InvalidCursorError, match="cursor no válido"):
            decode_cursor(cursor)

    def test_decode_non_string_sort_value_raises(self) -> None:
        """A non-string sort_value raises InvalidCursorError."""
        cursor = _raw_cursor({"id": "abc-123", "sort_value": 123})
        with pytest.raises(InvalidCursorError, match="cursor no válido"):
            decode_cursor(cursor)

    def test_cursor_is_opaque(self) -> None:
        """Cursor does not expose raw DB internals."""
        cursor = encode_cursor(id="some-id", sort_value="some-value")
        # Base64 encoding is opaque; the raw id is not visible
        assert "some-id" not in cursor


class TestOffsetDeprecationWarning:
    """Deprecation warning on offset usage in StandardQueryParams."""

    def test_offset_triggers_deprecation_warning(self) -> None:
        """Using offset!=0 without cursor emits DeprecationWarning."""
        from src.common.infrastructure.adapters.http.input.query_params import (
            StandardQueryParams,
        )

        with pytest.warns(DeprecationWarning, match="offset pagination is deprecated"):
            StandardQueryParams(offset=1, limit=10)

    def test_cursor_supresses_deprecation_warning(self) -> None:
        """Using cursor does NOT emit deprecation warning even with offset."""
        from src.common.infrastructure.adapters.http.input.query_params import (
            StandardQueryParams,
        )

        with warnings.catch_warnings():
            warnings.simplefilter("error")  # elevate warnings to errors
            StandardQueryParams(offset=1, limit=10, cursor="some-cursor")

    def test_default_offset_no_warning(self) -> None:
        """Default offset=0 does NOT emit deprecation warning."""
        from src.common.infrastructure.adapters.http.input.query_params import (
            StandardQueryParams,
        )

        with warnings.catch_warnings():
            warnings.simplefilter("error")
            StandardQueryParams(limit=10)


# ── Animal cursor pagination integration ─────────────────────────────


@pytest.mark.asyncio
class TestAnimalCursorPagination:
    """Cursor-based pagination on GET /cattle/animals."""

    async def _create_animals(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
        count: int,
    ) -> list[str]:
        """POST *count* animals via API and return their IDs in creation order."""
        ids: list[str] = []
        for i in range(count):
            payload = {
                "type_id": test_animal_type_id,
                "caravana": f"CRS-{uuid4().hex[:6]}-{i}",
                "breed": "CursorBreed",
                "tag": f"TAG-{uuid4().hex[:6]}-{i}",
                "date_of_birth": "2023-01-15",
                "initial_weight": 150.0 + i,
                "initial_weight_date": "2023-01-15",
            }
            resp = await client.post("/cattle/animals", json=payload)
            assert resp.status_code == 201, f"Animal creation failed: {resp.text}"
            ids.append(resp.json()["id"])
        return ids

    async def test_cursor_pagination_returns_items_and_next_cursor(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
    ) -> None:
        """First page returns items and a non-null next_cursor."""
        await self._create_animals(client, test_animal_type_id, count=15)

        # Start with an empty cursor (id=0) to get the first page
        cursor = encode_cursor("00000000-0000-0000-0000-000000000000")
        response = await client.get(
            "/cattle/animals",
            params={"cursor": cursor, "limit": 5},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert "items" in body
        assert "next_cursor" in body
        assert "total" in body
        assert body["next_cursor"] is not None, "Expected a next_cursor for page 1"
        assert body["total"] >= 15
        assert len(body["items"]) == 5, "Expected 5 items on first page"
        assert body["has_next"] is True

        # Follow the next cursor to page 2
        response2 = await client.get(
            "/cattle/animals",
            params={"cursor": body["next_cursor"], "limit": 5},
        )
        assert response2.status_code == 200, response2.text
        body2 = response2.json()
        assert len(body2["items"]) == 5, (
            f"Expected 5 items on page 2. Got {len(body2['items'])}. "
            f"total={body2.get('total')} has_next={body2.get('has_next')} "
            f"items={[(i.get('caravana')) for i in body2['items']]}"
        )
        assert body2["has_next"] is True

    async def test_cursor_last_page_returns_null_cursor(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
    ) -> None:
        """Last page returns null next_cursor."""
        await self._create_animals(client, test_animal_type_id, count=3)

        # Get first page with cursor=0 and limit=10 (covers all 3 items)
        cursor = encode_cursor("00000000-0000-0000-0000-000000000000")
        response = await client.get(
            "/cattle/animals",
            params={"cursor": cursor, "limit": 10},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["next_cursor"] is None, "Last page should have null next_cursor"
        assert body["total"] >= 3
        assert body["has_next"] is False

    async def test_old_offset_limit_still_works(
        self,
        client: AsyncClient,
        test_animal_type_id: str,
    ) -> None:
        """Legacy offset/limit still returns the CursorPage envelope."""
        await self._create_animals(client, test_animal_type_id, count=3)

        response = await client.get(
            "/cattle/animals",
            params={"offset": 0, "limit": 10},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        # Envelope shape (unified response for both pagination modes)
        assert isinstance(body, dict), "offset/limit should return the CursorPage envelope"
        assert isinstance(body["items"], list)
        assert len(body["items"]) >= 3


# ── User cursor pagination integration ───────────────────────────────


@pytest.mark.asyncio
class TestUserCursorPagination:
    """Cursor-based pagination on GET /auth/users."""

    async def test_admin_can_use_cursor_pagination(
        self,
        admin_role_client: AsyncClient,
        test_admin_role_user_id: str,
        test_viewer_user_id: str,
    ) -> None:
        """ADMIN can use cursor on GET /auth/users.

        Uses a cursor with id=0 (lowest possible) to get all users.
        """
        cursor = encode_cursor("00000000-0000-0000-0000-000000000000")
        response = await admin_role_client.get(
            "/auth/users",
            params={"cursor": cursor, "per_page": 10},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert "items" in body
        assert "next_cursor" in body
        assert "total" in body
        assert body["total"] >= 2  # admin + viewer
        assert len(body["items"]) >= 1

    async def test_admin_cursor_returns_null_on_last_page(
        self,
        admin_role_client: AsyncClient,
        test_admin_role_user_id: str,
    ) -> None:
        """Last page for users returns null next_cursor.

        Uses the highest possible UUID to guarantee we're past all real users.
        """
        cursor = encode_cursor("ffffffff-ffff-ffff-ffff-ffffffffffff")
        response = await admin_role_client.get(
            "/auth/users",
            params={"cursor": cursor, "per_page": 10},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["next_cursor"] is None, "Last page should have null next_cursor"
        assert len(body["items"]) == 0  # no items past max UUID

    async def test_users_cursor_pagination_follows_registration_date(
        self,
        admin_role_client: AsyncClient,
        seed_session: AsyncSession,
        test_tenant_id: UUID,
    ) -> None:
        """Pages follow created_at ASC even when UUID order is inverted (JD2)."""
        # Seed 3 users whose id order is the REVERSE of their created_at order.
        ids = sorted((uuid4() for _ in range(3)), key=lambda u: u.int, reverse=True)
        base = datetime(2020, 1, 1, tzinfo=timezone.utc)
        expected_names: list[str] = []
        for i, uid in enumerate(ids):
            name = f"CursorRegOrder-{uid.hex[:8]}"
            expected_names.append(name)
            seed_session.add(
                User(
                    id=uid,
                    name=name,
                    dni=uid.hex[:8],
                    email=f"cursor-reg-{uid.hex[:8]}@example.com",
                    password="not-used",
                    role="viewer",
                    tenant_id=test_tenant_id,
                    created_at=base + timedelta(days=i),
                ),
            )
        await seed_session.commit()

        # Start with a cursor whose sort_value is an ISO datetime, as the
        # real encoders (list_users_case / _users router) produce. A plain
        # id-only hand-crafted cursor keeps the legacy id keyset.
        cursor = encode_cursor("00000000-0000-0000-0000-000000000000", sort_value="1970-01-01T00:00:00+00:00")
        response = await admin_role_client.get(
            "/auth/users",
            params={"cursor": cursor, "per_page": 2, "search": "CursorRegOrder"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        page1_names = [item["name"] for item in body["items"]]
        assert page1_names == expected_names[:2], (
            f"Page 1 must be the 2 oldest users by created_at. Got {page1_names}, "
            f"expected {expected_names[:2]} (ids-desc seeding inverts uuid order)"
        )
        assert body["next_cursor"] is not None, "Expected a next_cursor after page 1"

        response2 = await admin_role_client.get(
            "/auth/users",
            params={"cursor": body["next_cursor"], "per_page": 2, "search": "CursorRegOrder"},
        )
        assert response2.status_code == 200, response2.text
        body2 = response2.json()
        page2_names = [item["name"] for item in body2["items"]]
        assert page2_names == expected_names[2:], (
            f"Page 2 must continue in registration-date order. Got {page2_names}, expected {expected_names[2:]}"
        )
        assert body2["next_cursor"] is None, "Last page should have null next_cursor"

    async def test_old_page_per_page_still_works(
        self,
        admin_role_client: AsyncClient,
        test_admin_role_user_id: str,
    ) -> None:
        """Legacy page/per_page still returns PaginatedUsersSchema."""
        response = await admin_role_client.get(
            "/auth/users",
            params={"page": 1, "per_page": 10},
        )

        assert response.status_code == 200, response.text
        body = response.json()
        # Legacy response has page and per_page fields
        assert "page" in body
        assert "per_page" in body
        assert "items" in body
        assert "total" in body
        assert body["page"] == 1
        assert body["per_page"] == 10


# ── Malformed cursor → 422 (JD3) ─────────────────────────────────────


@pytest.mark.asyncio
class TestMalformedCursor422:
    """Malformed cursor tokens yield 422 validation_error, never a 500."""

    async def test_users_endpoint_malformed_cursor_returns_422(
        self,
        admin_role_client: AsyncClient,
    ) -> None:
        """GET /auth/users with a garbage cursor returns 422 validation_error."""
        response = await admin_role_client.get(
            "/auth/users",
            params={"cursor": "garbage!"},
        )
        assert response.status_code == 422, f"Expected 422, got {response.status_code}: {response.text}"
        assert response.json()["error"]["code"] == "validation_error"

    async def test_animals_endpoint_malformed_cursor_returns_422(
        self,
        client: AsyncClient,
    ) -> None:
        """GET /cattle/animals with a garbage cursor returns 422 validation_error."""
        response = await client.get(
            "/cattle/animals",
            params={"cursor": "garbage!"},
        )
        assert response.status_code == 422, f"Expected 422, got {response.status_code}: {response.text}"
        assert response.json()["error"]["code"] == "validation_error"

    async def test_users_endpoint_non_uuid_cursor_id_returns_422(
        self,
        admin_role_client: AsyncClient,
    ) -> None:
        """A well-formed token whose id is not a UUID returns 422, not a 500."""
        cursor = _raw_cursor({"id": "not-a-uuid", "sort_value": "1970-01-01T00:00:00+00:00"})
        response = await admin_role_client.get(
            "/auth/users",
            params={"cursor": cursor},
        )
        assert response.status_code == 422, f"Expected 422, got {response.status_code}: {response.text}"
        assert response.json()["error"]["code"] == "validation_error"

    async def test_animals_endpoint_non_uuid_cursor_id_returns_422(
        self,
        client: AsyncClient,
    ) -> None:
        """Animals: a well-formed token whose id is not a UUID returns 422."""
        cursor = _raw_cursor({"id": "not-a-uuid", "sort_value": "whatever"})
        response = await client.get(
            "/cattle/animals",
            params={"cursor": cursor},
        )
        assert response.status_code == 422, f"Expected 422, got {response.status_code}: {response.text}"
        assert response.json()["error"]["code"] == "validation_error"
