"""Tarea Celery para la creación de preferencias de facturación mensual.

Es un wrapper fino: toda la orquestación vive en ``MonthlyBillingCase`` (capa de
aplicación). La tarea solo cablea el gateway, las URLs y la factory de UoW del
worker, y devuelve el resumen.
"""

from __future__ import annotations

import asyncio

from celery import shared_task

from src.billing.application.uses_cases.subscription_cases.monthly_billing_case import (
    MonthlyBillingCase,
)
from src.billing.infrastructure.adapters.payment_gateway.shared import (
    get_shared_mercadopago_client,
)
from src.common.infrastructure.core import settings
from src.common.infrastructure.persistence.uow import UnitOfWorkFactory
from src.common.utils import log


@shared_task
def monthly_billing_task() -> dict:
    """Crea preferencias de MercadoPago para las subscriptions ACTIVE cerca del fin del período.

    Returns:
        Un dict resumen con los conteos ``processed``, ``succeeded`` y ``failed``
        para monitoreo.
    """
    log.info("monthly_billing_task started")

    async def _run() -> dict:
        # Guarda: el cliente MP puede lanzar excepción si falta el access token. El
        # cliente compartido se reutiliza entre corridas del worker (se cierra solo al
        # apagar la app).
        try:
            gateway = get_shared_mercadopago_client()
        except Exception as exc:
            log.error("monthly_billing_task — failed to initialise MP client: {}", exc)
            return {"processed": 0, "succeeded": 0, "failed": 0}

        case = MonthlyBillingCase(
            uow_factory=UnitOfWorkFactory(),
            gateway=gateway,
            frontend_url=settings.FRONTEND_URL,
            webhook_url=settings.MP_WEBHOOK_URL,
        )
        return await case.execute()

    try:
        return asyncio.run(_run())
    except Exception:
        log.exception("monthly_billing_task — unexpected failure")
        return {"processed": 0, "succeeded": 0, "failed": 0}
