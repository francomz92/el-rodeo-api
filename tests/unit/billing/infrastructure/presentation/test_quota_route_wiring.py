"""Structural wiring of the quota gate on the enforcement routes (T5/T6/S1/S8/S9).

The gate is attached as an explicit FastAPI dependency on every write route of
a gated aggregate, with the operation it performs (S9): ``grow`` for a create or
invite, ``neutral`` for an edit or a role change, ``shrink`` for a sale,
deletion or deactivation. These tests read the mounted dependency graph
instead of issuing requests, so the wiring is pinned without a database; the
HTTP behaviour of the same routes is covered by
``tests/integration/billing/test_quota_read_only_mode_api.py`` and
``tests/integration/billing/test_quota_enforcement_api.py``.

Order is part of the contract (S8): ``require_role`` -> ``require_feature`` ->
``require_quota``. The exhaustive inventory of the same classification lives in
``test_quota_write_inventory.py``; this module pins the guard order and the
routes named by S9's table.
"""

from fastapi.routing import APIRoute

from src.auth.infrastructure.presentation.routers._tenants import tenant_router
from src.auth.infrastructure.presentation.routers._users import user_router
from src.billing.domain.services.quota_policy import QuotaOperation
from src.cattle.infrastructure.presentation.routers._animals import animals_router
from src.market.infrastructure.presentation.routers._sales import sale_router


def _route(router, path: str, method: str) -> APIRoute:
    """Return the mounted ``method path`` route of ``router``."""
    for route in router.routes:
        if isinstance(route, APIRoute) and route.path == path and method in route.methods:
            return route
    raise AssertionError(f"{method} {path} is not mounted")


def _guards(route: APIRoute) -> list[str]:
    """Endpoint-level guards in resolution order.

    A guard is labelled by the feature key it enforces, the quota resource it
    enforces, or ``role`` for the role guard.
    """
    guards: list[str] = []
    for dependency in route.dependant.dependencies:
        call = dependency.call
        feature = getattr(call, "feature", None)
        resource = getattr(call, "resource", None)
        if feature is not None:
            guards.append(feature)
        elif resource is not None:
            guards.append(resource)
        elif call.__qualname__.startswith("require_role"):
            guards.append("role")
    return guards


def _classification(route: APIRoute) -> tuple[str, QuotaOperation]:
    """The ``(resource, operation)`` the route's quota gate enforces."""
    for dependency in route.dependant.dependencies:
        resource = getattr(dependency.call, "resource", None)
        if resource is not None:
            return resource, dependency.call.operation  # type: ignore[attr-defined]
    raise AssertionError(f"{route.path} carries no quota gate")


class TestAnimalWriteQuotaWiring:
    """S1/S9: the animals aggregate is gated on create, edit and delete."""

    def test_create_animal_is_gated_by_the_animals_quota(self) -> None:
        assert "animals" in _guards(_route(animals_router, "/animals", "POST"))

    def test_create_animal_is_classified_growth(self) -> None:
        assert _classification(_route(animals_router, "/animals", "POST")) == ("animals", QuotaOperation.GROW)

    def test_quota_runs_after_role_and_feature(self) -> None:
        """S8: role -> feature -> quota, on every write of the aggregate."""
        for path, method in (("/animals", "POST"), ("/animals/{id}", "PUT"), ("/animals/{id}", "DELETE")):
            guards = _guards(_route(animals_router, path, method))
            assert guards.index("role") < guards.index("cattle.write") < guards.index("animals"), method

    def test_update_animal_is_classified_neutral(self) -> None:
        """S9: editing animal data neither grows nor shrinks usage."""
        assert _classification(_route(animals_router, "/animals/{id}", "PUT")) == ("animals", QuotaOperation.NEUTRAL)

    def test_delete_animal_is_classified_shrink(self) -> None:
        """S9: deleting an animal frees a slot, so it is never blocked."""
        assert _classification(_route(animals_router, "/animals/{id}", "DELETE")) == ("animals", QuotaOperation.SHRINK)

    def test_reads_are_not_quota_gated(self) -> None:
        """S9: every read stays available in read-only mode."""
        for method in ("GET",):
            for path in ("/animals", "/animals/{id}"):
                assert "animals" not in _guards(_route(animals_router, path, method))


class TestSaleQuotaWiring:
    """S9: a sale is the animals ``shrink`` operation (the escape hatch)."""

    def test_sale_creation_is_classified_shrink(self) -> None:
        assert _classification(_route(sale_router, "/sales", "POST")) == ("animals", QuotaOperation.SHRINK)

    def test_quota_runs_after_role_and_feature(self) -> None:
        guards = _guards(_route(sale_router, "/sales", "POST"))

        assert guards.index("role") < guards.index("market.write") < guards.index("animals")


class TestInviteQuotaWiring:
    """S1: inviting a user counts the ``users`` resource."""

    def test_invite_is_gated_by_the_users_quota(self) -> None:
        assert "users" in _guards(_route(tenant_router, "/invite", "POST"))

    def test_invite_is_classified_growth(self) -> None:
        assert _classification(_route(tenant_router, "/invite", "POST")) == ("users", QuotaOperation.GROW)

    def test_quota_runs_after_role(self) -> None:
        """S8: role -> quota (no feature key gates user management)."""
        guards = _guards(_route(tenant_router, "/invite", "POST"))

        assert guards == ["role", "users"]

    def test_tenant_registration_is_not_quota_gated(self) -> None:
        """PRESERVE: ``POST /auth/register`` provisions a tenant, it does not grow one."""
        assert _guards(_route(tenant_router, "/register", "POST")) == ["role"]


class TestUserWriteQuotaWiring:
    """S9: the users aggregate is gated on edit, role change and deactivation."""

    def test_profile_edit_is_classified_neutral(self) -> None:
        assert _classification(_route(user_router, "/users/me", "PUT")) == ("users", QuotaOperation.NEUTRAL)

    def test_role_change_is_classified_neutral(self) -> None:
        """A role change moves no user in or out, so it never adds usage (S9)."""
        assert _classification(_route(user_router, "/users/{user_id}/role", "PUT")) == (
            "users",
            QuotaOperation.NEUTRAL,
        )

    def test_deactivation_is_classified_shrink(self) -> None:
        """S9: deactivating a user frees a seat, so it is never blocked."""
        assert _classification(_route(user_router, "/users/{user_id}", "DELETE")) == ("users", QuotaOperation.SHRINK)

    def test_quota_runs_after_role_where_a_role_guard_exists(self) -> None:
        for path, method in (("/users/{user_id}/role", "PUT"), ("/users/{user_id}", "DELETE")):
            guards = _guards(_route(user_router, path, method))
            assert guards.index("role") < guards.index("users"), path
