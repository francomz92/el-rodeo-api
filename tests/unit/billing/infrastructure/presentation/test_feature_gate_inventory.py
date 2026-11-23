"""Exhaustive inventory of the feature-gate enforcement points.

The gate is applied per router (``<module>.read``) and per endpoint
(``<module>.write``), so coverage of "which endpoint is gated by which feature"
cannot be sampled: deleting one ``require_feature`` call from an endpoint no
integration test exercises leaves every other test green. This module pins the
*whole* wiring at once, without HTTP round-trips, by walking the FastAPI route
graph of the real router wiring and reading the feature key each mounted
dependency carries (``require_feature`` tags its closure with ``.feature``).

Frozen expectation matrix (``odd/tasks/pro-feature-gate.md`` S1/S2):
FREE = cattle.read+write, calendar.read · PRO = + calendar.write, finance.*,
market.*, reports.read · ENTERPRISE = + reports.export · billing/auth never
gated.

A route reports every feature it requires, in dependency order: router-level
dependencies are mounted before endpoint-level ones, so the report export route
requires ``reports.read`` (router) *and* ``reports.export`` (endpoint).
"""

from __future__ import annotations

from collections.abc import Iterable

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute, APIWebSocketRoute

from src.common.infrastructure.presentation.routers import configure_routers

#: Closed key set from S2: module + action, ~10 keys, no other key is valid.
PRO_FEATURE_KEYS = frozenset(
    {
        "cattle.read",
        "cattle.write",
        "calendar.read",
        "calendar.write",
        "finance.read",
        "finance.write",
        "market.read",
        "market.write",
        "reports.read",
        "reports.export",
    }
)

#: Route prefixes owned by the five PRO-gated modules (S1).
PRO_MODULE_PREFIXES = ("/cattle/", "/calendar/", "/finance/", "/market/", "/reports/")

#: Routes that must never be gated (S1: billing and auth are never gated).
NEVER_GATED_PREFIXES = ("/auth/", "/billing/", "/webhooks/")

#: Individually named never-gated routes: health probe, payment-gateway webhook,
#: notification WebSocket. Anchored explicitly so the assertion cannot go vacuous.
NEVER_GATED_ROUTES = frozenset(
    {
        "/health",
        "/billing/webhooks/mercadopago",
        "/ws/notifications",
    }
)

#: Frozen wiring: every gated route and the ordered list of features it requires.
#: 45 endpoints across 12 routers (cattle 12, finance 16, market 10,
#: calendar 4, reports 3). Derived from the real wiring and reviewed against S1.
EXPECTED_GATED_ROUTES: dict[str, list[str]] = {
    # ── Cattle (12): router-level cattle.read + endpoint-level cattle.write ──
    "GET /cattle/animals": ["cattle.read"],
    "GET /cattle/animals/{id}": ["cattle.read"],
    "POST /cattle/animals": ["cattle.read", "cattle.write"],
    "PUT /cattle/animals/{id}": ["cattle.read", "cattle.write"],
    "DELETE /cattle/animals/{id}": ["cattle.read", "cattle.write"],
    "GET /cattle/animals/{animal_id}/protocols": ["cattle.read"],
    "PUT /cattle/animals/{animal_id}/protocols/{id}": ["cattle.read", "cattle.write"],
    "DELETE /cattle/animals/{animal_id}/protocols/{id}": ["cattle.read", "cattle.write"],
    "GET /cattle/animal-types": ["cattle.read"],
    "POST /cattle/animal-types": ["cattle.read", "cattle.write"],
    "PUT /cattle/animal-types/{id}": ["cattle.read", "cattle.write"],
    "GET /cattle/params/animal-type": ["cattle.read"],
    # ── Calendar (4): FREE reads, PRO writes ───────────────────────
    "GET /calendar/events": ["calendar.read"],
    "POST /calendar/events": ["calendar.read", "calendar.write"],
    "PUT /calendar/events/{id}": ["calendar.read", "calendar.write"],
    "DELETE /calendar/events/{id}": ["calendar.read", "calendar.write"],
    # ── Finance (16): PRO reads and writes ────────────────────────
    "GET /finance/animal-supplies": ["finance.read"],
    "GET /finance/animal-supplies/{id}": ["finance.read"],
    "POST /finance/animal-supplies": ["finance.read", "finance.write"],
    "PUT /finance/animal-supplies/{id}": ["finance.read", "finance.write"],
    "DELETE /finance/animal-supplies/{id}": ["finance.read", "finance.write"],
    "GET /finance/animal-supply-types": ["finance.read"],
    "POST /finance/animal-supply-types": ["finance.read", "finance.write"],
    "PUT /finance/animal-supply-types/{id}": ["finance.read", "finance.write"],
    "DELETE /finance/animal-supply-types/{id}": ["finance.read", "finance.write"],
    "GET /finance/purchases": ["finance.read"],
    "GET /finance/purchases/{id}": ["finance.read"],
    "POST /finance/purchases": ["finance.read", "finance.write"],
    "POST /finance/purchases/{id}/confirm": ["finance.read", "finance.write"],
    "DELETE /finance/purchases/{id}": ["finance.read", "finance.write"],
    "GET /finance/params/animal-supply": ["finance.read"],
    "GET /finance/params/animal-supply-type": ["finance.read"],
    # ── Market (10): PRO reads and writes ─────────────────────────
    "GET /market/buyers": ["market.read"],
    "GET /market/buyers/{id}": ["market.read"],
    "POST /market/buyers": ["market.read", "market.write"],
    "PUT /market/buyers/{id}": ["market.read", "market.write"],
    "DELETE /market/buyers/{id}": ["market.read", "market.write"],
    "GET /market/sales": ["market.read"],
    "GET /market/sales/{id}": ["market.read"],
    "POST /market/sales": ["market.read", "market.write"],
    "PUT /market/sales/{id}": ["market.read", "market.write"],
    "DELETE /market/sales/{id}": ["market.read", "market.write"],
    # ── Reports (3): PRO reads, ENTERPRISE export ──────────────────────────
    "GET /reports/inventory-summary": ["reports.read"],
    "GET /reports/sales-summary": ["reports.read"],
    "GET /reports/export/sales-summary": ["reports.read", "reports.export"],
}

EXPECTED_GATED_ENDPOINT_COUNT = 45


def _feature_of(call: object) -> str | None:
    """Read the feature key a mounted dependency enforces, if it enforces one."""
    feature = getattr(call, "feature", None)
    return feature if isinstance(feature, str) else None


def _collect_features(dependant: object) -> list[str]:
    """Ordered features required by a route's dependency tree.

    Walks the compiled dependant tree so router-level dependencies (inherited by
    every route of the router) and endpoint-level ones are both seen, in the
    order FastAPI mounts them.
    """
    features: list[str] = []
    for sub_dependant in dependant.dependencies:  # type: ignore[attr-defined]
        feature = _feature_of(sub_dependant.call)
        if feature is not None:
            features.append(feature)
        features.extend(_collect_features(sub_dependant))
    return features


def _iter_http_routes(app: FastAPI) -> Iterable[tuple[str, APIRoute]]:
    """Yield ``("METHOD /path", route)`` for every HTTP route of the app."""
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in sorted(route.methods):
            yield f"{method} {route.path}", route


def _collect_gated_routes(app: FastAPI) -> dict[str, list[str]]:
    """Build ``{"METHOD /path": [features]}`` for every gated route of ``app``."""
    inventory: dict[str, list[str]] = {}
    for key, route in _iter_http_routes(app):
        features = _collect_features(route.dependant)
        if features:
            inventory[key] = features
    return inventory


@pytest.fixture(scope="module")
def wired_app() -> FastAPI:
    """The real router wiring, without the infrastructure of ``src.main``."""
    app = FastAPI()
    configure_routers(app)
    return app


def test_gated_route_inventory_matches_the_plan_matrix(wired_app: FastAPI) -> None:
    """Every enforcement point and its features match the frozen S1 inventory."""
    inventory = _collect_gated_routes(wired_app)

    missing = sorted(set(EXPECTED_GATED_ROUTES) - set(inventory))
    unexpected = sorted(set(inventory) - set(EXPECTED_GATED_ROUTES))
    assert missing == [], f"routes lost their feature gate: {missing}"
    assert unexpected == [], f"routes gained a feature gate: {unexpected}"

    for key in sorted(EXPECTED_GATED_ROUTES):
        assert inventory[key] == EXPECTED_GATED_ROUTES[key], key

    assert len(inventory) == EXPECTED_GATED_ENDPOINT_COUNT


def test_every_pro_module_route_is_gated(wired_app: FastAPI) -> None:
    """A new endpoint under a PRO module prefix cannot ship ungated."""
    gated = _collect_gated_routes(wired_app)

    ungated = [key for key, _ in _iter_http_routes(wired_app) if key.split(" ", 1)[1].startswith(PRO_MODULE_PREFIXES) and key not in gated]

    assert ungated == [], f"PRO module routes without a feature gate: {ungated}"


def test_never_gated_routes_carry_no_feature_gate(wired_app: FastAPI) -> None:
    """Billing, auth, health, MercadoPago webhook and WebSocket stay ungated (S1)."""
    seen = {route.path for route in wired_app.routes if isinstance(route, (APIRoute, APIWebSocketRoute))}
    assert NEVER_GATED_ROUTES <= seen, f"anchor routes missing from the app: {sorted(NEVER_GATED_ROUTES - seen)}"

    gated = _collect_gated_routes(wired_app)
    gated_paths = {key.split(" ", 1)[1] for key in gated}

    leaked = sorted(path for path in gated_paths if path in NEVER_GATED_ROUTES or path.startswith(NEVER_GATED_PREFIXES))
    assert leaked == [], f"never-gated routes are gated: {leaked}"


def test_every_gated_feature_key_is_in_the_closed_set(wired_app: FastAPI) -> None:
    """A typo such as ``cattle.reed`` can never pass as a valid feature key (S2)."""
    keys = {feature for features in _collect_gated_routes(wired_app).values() for feature in features}

    unknown = sorted(keys - PRO_FEATURE_KEYS)
    assert unknown == [], f"unknown feature keys in the wiring: {unknown}"
    assert keys == PRO_FEATURE_KEYS
