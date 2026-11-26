"""Structural wiring of the quota gate on the enforcement routes (T5/S1/S8).

The gate is attached as an explicit FastAPI dependency on exactly two routes:
``POST /cattle/animals`` (resource ``animals``) and ``POST /auth/invite``
(resource ``users``). These tests read the mounted dependency graph instead of
issuing requests, so the wiring is pinned without a database, and the HTTP
behaviour of the same routes is covered by
``tests/integration/billing/test_quota_enforcement_api.py``.

Order is part of the contract (S8): ``require_role`` -> ``require_feature`` ->
``require_quota``.
"""

from fastapi.routing import APIRoute

from src.auth.infrastructure.presentation.routers._tenants import tenant_router
from src.cattle.infrastructure.presentation.routers._animals import animals_router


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


class TestAnimalCreateQuotaWiring:
    """S1: creating an animal counts the ``animals`` resource."""

    def test_create_animal_is_gated_by_the_animals_quota(self) -> None:
        assert "animals" in _guards(_route(animals_router, "/animals", "POST"))

    def test_quota_runs_after_role_and_feature(self) -> None:
        """S8: role -> feature -> quota."""
        guards = _guards(_route(animals_router, "/animals", "POST"))

        assert guards.index("role") < guards.index("cattle.write") < guards.index("animals")

    def test_other_animal_write_endpoints_are_not_quota_gated(self) -> None:
        """PRESERVE: T5 wires the create path only; edits and deletes keep theirs."""
        for method in ("PUT", "DELETE"):
            assert "animals" not in _guards(_route(animals_router, "/animals/{id}", method))


class TestInviteQuotaWiring:
    """S1: inviting a user counts the ``users`` resource."""

    def test_invite_is_gated_by_the_users_quota(self) -> None:
        assert "users" in _guards(_route(tenant_router, "/invite", "POST"))

    def test_quota_runs_after_role(self) -> None:
        """S8: role -> quota (no feature key gates user management)."""
        guards = _guards(_route(tenant_router, "/invite", "POST"))

        assert guards == ["role", "users"]

    def test_tenant_registration_is_not_quota_gated(self) -> None:
        """PRESERVE: ``POST /auth/register`` provisions a tenant, it does not grow one."""
        assert _guards(_route(tenant_router, "/register", "POST")) == ["role"]
