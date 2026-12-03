"""Tarea Celery para el vencimiento de subscriptions en trial.

Es un wrapper fino: toda la orquestación vive en ``ExpireTrialsBatchCase`` (capa de
aplicación). La tarea solo cablea la factory de UoW del worker y devuelve el
resumen.
"""

from __future__ import annotations

import asyncio

from celery import shared_task

from src.billing.application.uses_cases.trial_cases.expire_trials_batch_case import (
    ExpireTrialsBatchCase,
)
from src.common.infrastructure.persistence.uow import UnitOfWorkFactory
from src.common.utils import log


@shared_task
def expire_trials_task() -> dict:
    """Vence las subscriptions en TRIAL cuyo período de prueba ya terminó.

    Returns:
        Un dict resumen con los conteos ``processed``, ``succeeded`` y ``failed``
        para monitoreo.
    """
    log.info("expire_trials_task started")

    async def _run() -> dict:
        case = ExpireTrialsBatchCase(uow_factory=UnitOfWorkFactory())
        return await case.execute()

    # R1/R3-1: una falla inesperada debe llegar a Celery como FAILURE. Devolver un
    # resumen en cero haría indistinguible una corrida caída de una corrida vacía y
    # sana, así que la excepción deliberadamente no se captura aquí.
    return asyncio.run(_run())
