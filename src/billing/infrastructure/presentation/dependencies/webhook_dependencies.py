"""Inyección de dependencias para los casos de webhook de billing."""

from typing import Annotated

from fastapi import Depends

from src.billing.application.uses_cases.webhook_cases.handle_ipn_case import (
    HandleIpnCase,
)
from src.billing.domain.repositories import IPlanRepository
from src.billing.infrastructure.adapters.payment_event_bus_factory import (
    PaymentEventBusFactory,
)
from src.billing.infrastructure.presentation.dependencies.subscription_dependencies import (
    GetMercadoPagoHttpClient,
)
from src.common.infrastructure.core import settings
from src.common.infrastructure.presentation.dependencies.notifier import (
    GetNotifierClient,
)
from src.common.infrastructure.presentation.dependencies.uow import (
    GetUnitOfWork,
    GetUoWFactory,
)


def _get_plan_repository(uow: GetUnitOfWork) -> IPlanRepository:
    """Resuelve IPlanRepository desde el registro de la Unit of Work."""
    return uow.get_repository(IPlanRepository)


def _get_handle_ipn_case(
    gateway: GetMercadoPagoHttpClient,
    plan_repo: Annotated[IPlanRepository, Depends(_get_plan_repository)],
    uow_factory: GetUoWFactory,
    notifier: GetNotifierClient,
) -> HandleIpnCase:
    """Construye HandleIpnCase.

    El cliente de MercadoPago se resuelve a través del alias público declarado en
    ``subscription_dependencies`` (el único dueño de la factory del gateway); este
    módulo importa ese alias en lugar de redeclararlo o ir a buscar la factory
    privada.
    """
    event_bus_factory = PaymentEventBusFactory(notifier)
    return HandleIpnCase(
        gateway=gateway,
        plan_repo=plan_repo,
        uow_factory=uow_factory,
        event_bus_factory=event_bus_factory,
        webhook_secret=settings.MP_WEBHOOK_SECRET,
    )


# ``GetMercadoPagoHttpClient`` se declara una sola vez, en ``subscription_dependencies``
# (F2-4 map #20), y se importa aquí para que ambos archivos de dependencias compartan
# una única factory.
GetHandleIpnCase = Annotated[HandleIpnCase, Depends(_get_handle_ipn_case)]
__all__ = ["GetHandleIpnCase", "GetMercadoPagoHttpClient"]
