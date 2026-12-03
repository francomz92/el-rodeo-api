"""ReconcileExpiredSubscriptionsBatchCase — degrada cada suscripción ACTIVE vencida.

Batch de un worker de sistema: recorre TODOS los tenants, así que activa
``bypass_filter`` en su unidad de trabajo — la señal estándar entre tenants para
cualquier ``TenantAwareRepository`` que construya la UoW. Los repositories de
billing acotan ``tenant_id`` de forma explícita en cada consulta y no heredan de
``TenantAwareRepository``, así que el flag no cambia sus consultas (F2-4 map #8).
Cada suscripción se confirma de forma individual; los errores se registran por
suscripción sin romper el batch.

Decisión (odd/tasks/subscription-expiry-reconciliation.md S1/S2): sin período de
gracia. Una fila ``ACTIVE`` cuyo ``current_period_end`` ya pasó se mueve a
``status = EXPIRED`` y ``plan_id = FREE`` en la misma escritura, igual que
``ExpireTrialsBatchCase``.

R4-lost-update: la transición es UNA sola sentencia guardada
(``expire_if_still_lapsed``), así que una fila renovada después de la consulta
puntual queda intacta y se cuenta como ``skipped`` en lugar de sobrescribirse.
"""

from __future__ import annotations

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.repositories import IPlanRepository, ISubscriptionRepository
from src.common.application.ports.uow import IUoWFactory
from src.common.utils import log


class ReconcileExpiredSubscriptionsBatchCase:
    """Use case que pasa cada suscripción ACTIVE vencida a EXPIRED/FREE."""

    def __init__(self, uow_factory: IUoWFactory) -> None:
        self.uow_factory = uow_factory

    async def execute(self) -> dict:
        """Concilia las suscripciones ACTIVE cuyo período actual ya terminó.

        Busca todas las suscripciones con estado ACTIVE y un ``current_period_end``
        en el pasado, les pone el estado EXPIRED y las mueve al plan FREE. Esto
        cierra la brecha que deja abierta un webhook de facturación perdido: el
        feature gate lee el estado en tiempo de request, así que un tenant
        conciliado pierde el plan pago en su siguiente request.

        Cada fila se degrada con una única escritura guardada: una fila que dejó
        de coincidir (se renovó, o ya estaba conciliada) queda intacta y se cuenta
        como ``skipped``.

        Returns:
            Un diccionario resumen con los conteos de ``processed``, ``succeeded``,
            ``failed`` y ``skipped`` para el monitoreo.
        """
        uow = self.uow_factory()
        # Worker de sistema que recorre todos los tenants. No tiene efecto en los
        # repositories de billing (acotan tenant_id por consulta — F2-4 map #8),
        # pero es la señal estándar para cualquier TenantAwareRepository que
        # construya esta UoW.
        uow.bypass_filter = True

        async with uow:
            sub_repo: ISubscriptionRepository = uow.get_repository(ISubscriptionRepository)
            plan_repo: IPlanRepository = uow.get_repository(IPlanRepository)

            free_plan = await plan_repo.get_by_plan_type(PlanTypeEntity.FREE)
            if free_plan is None:
                log.warning("reconcile_expired_subscriptions_batch — FREE plan not found, skipping expired subscription reconciliation")
                return {"processed": 0, "succeeded": 0, "failed": 0, "skipped": 0}

            subs = await sub_repo.list_expired_active()

            if not subs:
                log.info("reconcile_expired_subscriptions_batch — no expired subscriptions to process")
                return {"processed": 0, "succeeded": 0, "failed": 0, "skipped": 0}

            succeeded = 0
            failed = 0
            skipped = 0

            for sub in subs:
                try:
                    downgraded = await sub_repo.expire_if_still_lapsed(sub.id, free_plan.id)
                    if not downgraded:
                        # Se renovó después de la consulta del batch — no es un fallo.
                        log.info(
                            "reconcile_expired_subscriptions_batch — no longer lapsed, skipped",
                            tenant_id=str(sub.tenant_id),
                            sub_id=str(sub.id),
                        )
                        skipped += 1
                        continue
                    await uow.commit()
                    log.info(
                        "reconcile_expired_subscriptions_batch — reconciled expired subscription",
                        tenant_id=str(sub.tenant_id),
                        sub_id=str(sub.id),
                    )
                    succeeded += 1
                except Exception:
                    await uow.rollback()
                    log.exception(
                        "reconcile_expired_subscriptions_batch — failed for subscription",
                        tenant_id=str(sub.tenant_id),
                        sub_id=str(sub.id),
                    )
                    failed += 1

            log.info(
                "reconcile_expired_subscriptions_batch completed",
                processed=len(subs),
                succeeded=succeeded,
                failed=failed,
                skipped=skipped,
            )
            return {"processed": len(subs), "succeeded": succeeded, "failed": failed, "skipped": skipped}
