"""Tarea Celery para la reconciliación de subscriptions ACTIVE vencidas.

Es un wrapper fino: toda la orquestación vive en
``ReconcileExpiredSubscriptionsBatchCase`` (capa de aplicación). La tarea solo
cablea la factory de UoW del worker y devuelve el resumen.
"""

from __future__ import annotations

import asyncio

from celery import shared_task

from src.billing.application.uses_cases.subscription_cases.reconcile_expired_subscriptions_batch_case import (
    ReconcileExpiredSubscriptionsBatchCase,
)
from src.common.infrastructure.persistence.uow import UnitOfWorkFactory
from src.common.utils import log


@shared_task
def reconcile_expired_subscriptions_task() -> dict:
    """Baja de plan las subscriptions ACTIVE cuyo período actual ya terminó.

    Returns:
        Un dict resumen con los conteos ``processed``, ``succeeded``, ``failed`` y
        ``skipped`` para monitoreo.
    """
    log.info("reconcile_expired_subscriptions_task started")

    async def _run() -> dict:
        case = ReconcileExpiredSubscriptionsBatchCase(uow_factory=UnitOfWorkFactory())
        return await case.execute()

    # R1/R3-1: una falla inesperada debe llegar a Celery como FAILURE. Devolver un
    # resumen en cero haría indistinguible una corrida caída de una corrida vacía y
    # sana, así que la excepción deliberadamente no se captura aquí.
    return asyncio.run(_run())
