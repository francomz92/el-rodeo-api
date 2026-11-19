"""F2-4 map #20 (odd/tasks/billing-refactor.md): single gateway dependency wiring.

``subscription_dependencies`` owns the private MercadoPago client factory and
its public alias; ``webhook_dependencies`` imports the public alias only.
``_get_change_plan_case`` receives the checkout case through
``Depends(_get_create_checkout_case)`` instead of calling the factory
directly, so FastAPI dependency overrides keep applying to both flows.
"""

from inspect import getsource, signature
from typing import get_args
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.params import Depends as DependsMarker
from httpx import ASGITransport, AsyncClient

from src.billing.infrastructure.presentation.dependencies import (
    subscription_dependencies,
    webhook_dependencies,
)
from src.billing.infrastructure.presentation.dependencies.subscription_dependencies import (
    GetChangePlanCase,
    _get_change_plan_case,
    _get_create_checkout_case,
    _get_mercadopago_http_client,
)
from src.common.infrastructure.presentation.dependencies.uow import _get_uow


class TestSingleGatewayClientOwner:
    def test_webhook_dependencies_reuse_the_public_alias(self) -> None:
        """The alias object is declared once and imported, never re-declared."""
        assert (
            webhook_dependencies.GetMercadoPagoHttpClient
            is subscription_dependencies.GetMercadoPagoHttpClient
        )

    def test_webhook_dependencies_do_not_import_the_private_factory(self) -> None:
        assert "_get_mercadopago_http_client" not in vars(webhook_dependencies)
        # Source check too: no `as`-renamed private import sneaking in.
        assert "_get_mercadopago_http_client" not in getsource(webhook_dependencies)

    def test_handle_ipn_case_resolves_the_gateway_through_the_shared_alias(self) -> None:
        annotation = signature(webhook_dependencies._get_handle_ipn_case).parameters["gateway"].annotation
        assert annotation is subscription_dependencies.GetMercadoPagoHttpClient


class TestChangePlanCaseDependsWiring:
    def test_create_checkout_case_is_obtained_through_depends(self) -> None:
        """The parameter carries Annotated[..., Depends(_get_create_checkout_case)]
        rather than the factory being called inside the body."""
        annotation = signature(_get_change_plan_case).parameters["create_checkout_case"].annotation
        metadata = get_args(annotation)[1:]
        assert any(
            isinstance(marker, DependsMarker) and marker.dependency is _get_create_checkout_case
            for marker in metadata
        )

    async def test_dependency_override_reaches_the_checkout_case(self) -> None:
        """Overriding the shared client factory still feeds the checkout case
        built inside _get_change_plan_case (the integration-test override point)."""
        fake_gateway = MagicMock()
        fake_uow = MagicMock()
        captured: dict = {}

        application = FastAPI()

        @application.get("/probe")
        def probe(change_plan_case: GetChangePlanCase) -> dict:
            captured["case"] = change_plan_case
            return {"ok": True}

        application.dependency_overrides[_get_mercadopago_http_client] = lambda: fake_gateway
        application.dependency_overrides[_get_uow] = lambda: fake_uow

        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/probe")

        assert response.status_code == 200
        case = captured["case"]
        assert case.uow is fake_uow
        assert case.create_checkout_case.gateway is fake_gateway
