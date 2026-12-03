"""Tarea periódica de Celery que reenvía los eventos pendientes del outbox a los suscriptores de webhook.

La tarea ``outbox_forwarder_task`` se ejecuta cada 60 segundos (configurada en
``cron_tasks_register.py``), toma las filas PENDING de ``EventOutbox``, las
cruza con los registros activos de ``WebhookSubscription`` por tipo de evento y
entrega requests HTTP POST firmados.
"""

from __future__ import annotations

import asyncio

from celery import shared_task

from src.common.domain.repositories.webhook_subscription_repository_port import (
    IWebhookSubscriptionRepository,
)
from src.common.infrastructure.events.outbox_repository import OutboxRepository
from src.common.infrastructure.events.webhook_dispatcher import WebhookDispatcher
from src.common.infrastructure.persistence.connections.db import WorkerSessionMaker
from src.common.infrastructure.persistence.uow import UnitOfWork
from src.common.infrastructure.security.fernet_engine import FernetEngine
from src.common.utils import log

OUTBOX_BATCH_LIMIT = 50
MAX_OUTBOX_RETRIES = 5


@shared_task
def outbox_forwarder_task() -> dict:
    """Reenvía los eventos pendientes del outbox a los suscriptores de webhook que correspondan.

    Consulta hasta ``OUTBOX_BATCH_LIMIT`` eventos PENDING, busca todas las
    WebhookSubscription activas cuya lista ``subscribed_events`` contiene el tipo
    de evento y hace POST de un payload firmado a la URL de cada suscriptor.

    Los eventos se marcan como SENT solo cuando todas las entregas tienen éxito.
    Si alguna entrega falla, el evento se marca como FAILED y se incrementa el
    ``failure_count`` del suscriptor (se desactiva automáticamente al llegar a 5).

    Returns:
        Un dict resumen con los conteos ``processed``, ``succeeded`` y ``failed``.
    """
    log.info("outbox_forwarder_task started")

    async def _run() -> dict:
        async with UnitOfWork(session=WorkerSessionMaker(), bypass_filter=True) as uow:
            try:
                outbox_repo = OutboxRepository(uow.db)
                webhook_repo: IWebhookSubscriptionRepository = uow.get_repository(IWebhookSubscriptionRepository)

                # 1. Obtiene los eventos pendientes y los FAILED reintentables (los más antiguos primero, lote limitado)
                pending = await outbox_repo.get_pending(OUTBOX_BATCH_LIMIT)

                if not pending:
                    log.info("outbox_forwarder_task — no pending events")
                    return {"processed": 0, "succeeded": 0, "failed": 0}

                # 2. Obtiene las suscripciones de webhook activas (cross-tenant mediante bypass_filter)
                subscriptions = await webhook_repo.list_all_active()

                if not subscriptions:
                    log.info("outbox_forwarder_task — no active subscriptions")
                    # Marca todos como SENT (no hay suscriptores a notificar)
                    for event in pending:
                        await outbox_repo.mark_sent(event)
                    await uow.commit()
                    return {
                        "processed": len(pending),
                        "succeeded": len(pending),
                        "failed": 0,
                    }

                # 3. Construye el índice de suscriptores: event_type -> lista de suscripciones
                subs_by_event: dict[str, list] = {}
                for sub in subscriptions:
                    for evt_type in sub.subscribed_events:
                        subs_by_event.setdefault(evt_type, []).append(sub)

                dispatcher = WebhookDispatcher()
                succeeded = 0
                failed = 0

                # 4. Entrega cada evento
                for event in pending:
                    subscribers = subs_by_event.get(event.event_type, [])
                    if not subscribers:
                        # Nadie está suscrito a este tipo de evento — se marca como sent
                        await outbox_repo.mark_sent(event)
                        succeeded += 1
                        continue

                    all_ok = True
                    for sub in subscribers:
                        # Descifra el secreto — se guarda cifrado y se usa en claro para el HMAC
                        # Recurre al valor sin cifrar por compatibilidad con los secretos
                        # guardados antes de añadir el cifrado.
                        try:
                            plain_secret = FernetEngine.decrypt_secret(sub.secret)
                        except Exception:
                            plain_secret = sub.secret
                        ok = await dispatcher.dispatch(
                            url=sub.url,
                            secret=plain_secret,
                            payload=event.payload,
                            event_id=str(event.event_id),
                        )
                        if not ok:
                            all_ok = False
                            sub.failure_count += 1
                            deactivate = sub.failure_count >= 5
                            if deactivate:
                                sub.is_active = False
                            await webhook_repo.update(
                                id=sub.id,
                                failure_count=sub.failure_count,
                                is_active=False if deactivate else None,
                            )
                            if deactivate:
                                log.warning(
                                    "Deactivated webhook {} after {} failures",
                                    sub.id,
                                    sub.failure_count,
                                )

                    if all_ok:
                        await outbox_repo.mark_sent(event)
                        succeeded += 1
                    else:
                        event.retry_count += 1
                        if event.retry_count >= MAX_OUTBOX_RETRIES:
                            await outbox_repo.mark_failed(event)
                            log.warning(
                                "Outbox event {} (type={}) permanently failed after {} retries",
                                event.id,
                                event.event_type,
                                event.retry_count,
                            )
                        failed += 1

                await uow.commit()

                log.info("outbox_forwarder_task completed")
                return {
                    "processed": len(pending),
                    "succeeded": succeeded,
                    "failed": failed,
                }
            except Exception:
                await uow.rollback()
                raise

    try:
        return asyncio.run(_run())
    except Exception:
        log.exception("outbox_forwarder_task — unexpected failure")
        return {"processed": 0, "succeeded": 0, "failed": 0}
