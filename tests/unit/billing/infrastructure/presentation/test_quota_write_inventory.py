"""Exhaustive inventory of the quota classification of the gated aggregates (S9/T7).

Read-only mode above the limit is only as good as the classification behind
it: an endpoint that writes a gated aggregate without being classified stays
silently open (it grows usage over the limit) or silently blocked (it is a
reduction nobody can use). Sampling is not enough — a new ``POST`` under
``/cattle/animals`` would pass every other test — so this module pins the
*whole* wiring at once, without HTTP round-trips, by walking the route graph
built by the real router wiring (``configure_routers``) and reading the
resource and operation each mounted ``require_quota`` dependency carries.

The inventory is derived from the routers, never from a path list:

* every write route under an aggregate tree (``AGGREGATE_TREES``) must be
  classified for that aggregate's resource;
* ``AGGREGATE_ROUTES`` names the individual write routes that change a gated
  aggregate from outside its tree — today ``POST /market/sales``, the sale
  that moves an animal to ``SOLD`` and therefore the ``shrink`` operation of
  the ``animals`` aggregate (S9 names "venta" explicitly);
* ``EXCLUDED_WRITE_ROUTES`` is the reviewed list of write routes that are
  *not* a write of a gated aggregate, each with its reason. The list is
  asserted to stay real: an exclusion that stops matching a mounted route, or
  that hides a mounted gate, fails the module.

``EXPECTED_CLASSIFICATION`` freezes today's answer to the S9 table (which
operation each live endpoint performs). It is deliberately exhaustive in both
directions: adding, removing or reclassifying a route forces a deliberate
update here instead of drifting silently.
"""

from __future__ import annotations

from collections.abc import Iterable

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute

from src.billing.domain.services.quota_policy import QuotaOperation
from src.common.infrastructure.presentation.routers import configure_routers

#: HTTP methods that write.
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

#: Gated aggregates (the ones with a usage counter) and the path trees that
#: write them. Every write route below one of these prefixes must be
#: classified, so a new endpoint is caught instead of shipping unclassified.
AGGREGATE_TREES: dict[str, str] = {
    "/cattle/animals": "animals",
    "/auth/users": "users",
    "/auth/invite": "users",
}

#: Write routes outside the trees that still change a gated aggregate.
AGGREGATE_ROUTES: dict[str, str] = {
    # A sale flips the animal to SOLD, which is the `shrink` operation of the
    # `animals` aggregate (S9: "venta, eliminación").
    "POST /market/sales": "animals",
}

#: Reviewed write routes that do not write a gated aggregate. Each entry is
#: asserted to match a mounted, ungated route.
EXCLUDED_WRITE_ROUTES: dict[str, str] = {
    "POST /auth/register": (
        "provisions a new tenant (SUPER_ADMIN only): the tenant has no plan yet, so a quota gate would fail closed and break provisioning"
    ),
    "POST /auth/password-change": "credential flow: it creates and deactivates no user",
    "POST /auth/logout": "session flow: it creates and deactivates no user",
    "POST /auth/refresh": "session flow: it creates and deactivates no user",
    "PUT /cattle/animals/{animal_id}/protocols/{id}": (
        "protocols aggregate: its READY/NOT_READY flip keeps the animal counted, so usage does not change"
    ),
    "DELETE /cattle/animals/{animal_id}/protocols/{id}": (
        "protocols aggregate: deleting a protocol does not change how many animals the tenant has"
    ),
}

#: The S9 table applied to today's routes: (aggregate, operation) per endpoint.
EXPECTED_CLASSIFICATION: dict[str, tuple[str, QuotaOperation]] = {
    # animals: grow = create, shrink = sale/deletion, neutral = editing data
    "POST /cattle/animals": ("animals", QuotaOperation.GROW),
    "PUT /cattle/animals/{id}": ("animals", QuotaOperation.NEUTRAL),
    "DELETE /cattle/animals/{id}": ("animals", QuotaOperation.SHRINK),
    "POST /market/sales": ("animals", QuotaOperation.SHRINK),
    # users: grow = invite, shrink = deactivation, neutral = role change/edit,
    # neutral = editing user data
    "POST /auth/invite": ("users", QuotaOperation.GROW),
    "PUT /auth/users/{user_id}/role": ("users", QuotaOperation.NEUTRAL),
    "PUT /auth/users/me": ("users", QuotaOperation.NEUTRAL),
    "DELETE /auth/users/{user_id}": ("users", QuotaOperation.SHRINK),
}


def _iter_http_routes(app: FastAPI) -> Iterable[tuple[str, APIRoute]]:
    """Yield ``("METHOD /path", route)`` for every HTTP route of ``app``."""
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in sorted(route.methods):
            yield f"{method} {route.path}", route


def _classifications(dependant: object) -> list[tuple[str, QuotaOperation]]:
    """Ordered ``(resource, operation)`` pairs mounted on a route's dependency tree.

    Walks the compiled dependant tree so router-level dependencies and
    endpoint-level ones are both seen.
    """
    found: list[tuple[str, QuotaOperation]] = []
    for sub_dependant in dependant.dependencies:  # type: ignore[attr-defined]
        call = sub_dependant.call
        resource = getattr(call, "resource", None)
        operation = getattr(call, "operation", None)
        if isinstance(resource, str):
            found.append((resource, operation))
        found.extend(_classifications(sub_dependant))
    return found


def _aggregate_of(key: str) -> str | None:
    """Gated aggregate a ``METHOD /path`` write route belongs to, if any."""
    method, path = key.split(" ", 1)
    if method not in WRITE_METHODS:
        return None
    if key in EXCLUDED_WRITE_ROUTES:
        return None
    if key in AGGREGATE_ROUTES:
        return AGGREGATE_ROUTES[key]
    for prefix, resource in AGGREGATE_TREES.items():
        if path == prefix or path.startswith(f"{prefix}/"):
            return resource
    return None


def _gated_aggregate_write_routes(app: FastAPI) -> dict[str, str]:
    """``{"METHOD /path": aggregate}`` for every write route of a gated aggregate."""
    return {key: aggregate for key, _ in _iter_http_routes(app) if (aggregate := _aggregate_of(key)) is not None}


def _unclassified_write_routes(app: FastAPI) -> list[str]:
    """Write routes of a gated aggregate that carry no quota classification."""
    unclassified: list[str] = []
    for key, route in _iter_http_routes(app):
        if _aggregate_of(key) is None:
            continue
        if not _classifications(route.dependant):
            unclassified.append(key)
    return sorted(unclassified)


@pytest.fixture(scope="module")
def wired_app() -> FastAPI:
    """The real router wiring, without the infrastructure of ``src.main``."""
    app = FastAPI()
    configure_routers(app)
    return app


def test_every_write_route_of_a_gated_aggregate_is_classified(wired_app: FastAPI) -> None:
    """T7/S9: no write endpoint of a gated aggregate stays silently open."""
    assert _unclassified_write_routes(wired_app) == []


def test_each_classification_targets_the_aggregate_that_owns_the_route(wired_app: FastAPI) -> None:
    """A gate on the wrong resource would enforce the wrong quota."""
    misdirected: list[str] = []
    for key, route in _iter_http_routes(wired_app):
        aggregate = _aggregate_of(key)
        if aggregate is None:
            continue
        resources = {resource for resource, _ in _classifications(route.dependant)}
        if resources != {aggregate}:
            misdirected.append(f"{key}: expected {aggregate}, found {sorted(resources)}")

    assert misdirected == []


def test_the_frozen_s9_classification_matches_the_wiring(wired_app: FastAPI) -> None:
    """The S9 table, endpoint by endpoint, in both directions."""
    actual: dict[str, tuple[str, QuotaOperation]] = {}
    for key, route in _iter_http_routes(wired_app):
        classifications = _classifications(route.dependant)
        if not classifications:
            continue
        assert len(classifications) == 1, f"{key} carries more than one quota gate: {classifications}"
        actual[key] = classifications[0]

    missing = sorted(set(EXPECTED_CLASSIFICATION) - set(actual))
    unexpected = sorted(set(actual) - set(EXPECTED_CLASSIFICATION))
    assert missing == [], f"routes lost their quota classification: {missing}"
    assert unexpected == [], f"routes gained a quota classification: {unexpected}"

    for key in sorted(EXPECTED_CLASSIFICATION):
        resource, operation = actual[key]
        assert actual[key] == EXPECTED_CLASSIFICATION[key], key


def test_read_routes_are_never_quota_gated(wired_app: FastAPI) -> None:
    """S9: every read stays available, above the limit included."""
    gated_reads = [
        key
        for key, route in _iter_http_routes(wired_app)
        if key.split(" ", 1)[0] not in WRITE_METHODS and _classifications(route.dependant)
    ]

    assert gated_reads == []


def test_no_classification_lives_outside_the_gated_aggregates(wired_app: FastAPI) -> None:
    """The inventory cannot hide a gate on a route it does not own."""
    strays = [key for key, route in _iter_http_routes(wired_app) if _aggregate_of(key) is None and _classifications(route.dependant)]

    assert strays == []


def test_excluded_write_routes_are_mounted_and_ungated(wired_app: FastAPI) -> None:
    """An exclusion must stay real: no stale entry, and no gate hidden behind it."""
    mounted = dict(_iter_http_routes(wired_app))
    stale = sorted(set(EXCLUDED_WRITE_ROUTES) - set(mounted))
    assert stale == [], f"exclusions that no longer match a mounted route: {stale}"

    hidden = sorted(key for key in EXCLUDED_WRITE_ROUTES if _classifications(mounted[key].dependant))
    assert hidden == [], f"excluded routes that do carry a quota gate: {hidden}"


def test_an_unclassified_write_route_is_reported() -> None:
    """The inventory fails on a new endpoint instead of leaving it open."""
    app = FastAPI()
    router = APIRouter(prefix="/cattle/animals")

    @router.post("/{animal_id}/reactivate")
    async def reactivate(animal_id: str) -> None:  # pragma: no cover - never called
        """A future write of the animals aggregate, mounted without a gate."""

    app.include_router(router)

    assert _unclassified_write_routes(app) == ["POST /cattle/animals/{animal_id}/reactivate"]
