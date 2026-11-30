"""Celery task for expired ACTIVE subscription reconciliation.

Thin wrapper: all orchestration lives in
``ReconcileExpiredSubscriptionsBatchCase`` (application layer). The task only
wires the worker UoW factory and returns the summary.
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
    """Downgrade ACTIVE subscriptions whose current period has ended.

    Returns:
        A summary dict with ``processed``, ``succeeded``, ``failed``, and
        ``skipped`` counts for monitoring.
    """
    log.info("reconcile_expired_subscriptions_task started")

    async def _run() -> dict:
        case = ReconcileExpiredSubscriptionsBatchCase(uow_factory=UnitOfWorkFactory())
        return await case.execute()

    # R1/R3-1: an unexpected failure must reach Celery as a FAILURE. Returning
    # a zeroed summary would make a crashed run indistinguishable from a
    # healthy empty one, so the exception is deliberately not caught here.
    return asyncio.run(_run())
