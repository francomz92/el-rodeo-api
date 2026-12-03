"""ExpireTrialsBatchCase — vence cada suscripción de prueba pasado su fin.

Batch de un worker de sistema: recorre TODOS los tenants, así que activa
``bypass_filter`` en su unidad de trabajo — la señal estándar entre tenants para
cualquier ``TenantAwareRepository`` que construya la UoW. Los repositories de
billing acotan ``tenant_id`` de forma explícita en cada consulta y no heredan de
``TenantAwareRepository``, así que el flag no cambia sus consultas (F2-4 map #8).
Cada suscripción se confirma de forma individual; los errores se registran por
suscripción sin romper el batch.
"""

from __future__ import annotations

from dataclasses import replace

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.repositories import IPlanRepository, ISubscriptionRepository
from src.common.application.ports.uow import IUoWFactory
from src.common.utils import log


class ExpireTrialsBatchCase:
    """Use case que pasa cada suscripción TRIAL vencida a EXPIRED/FREE."""

    def __init__(self, uow_factory: IUoWFactory) -> None:
        self.uow_factory = uow_factory

    async def execute(self) -> dict:
        """Vence las suscripciones TRIAL cuyo período de prueba ya terminó.

        Busca todas las suscripciones con estado TRIAL y un ``trial_end`` en el
        pasado, les pone el estado EXPIRED y las mueve al plan FREE. Así los
        tenants vencidos quedan con el plan y los límites correctos.

        Returns:
            Un diccionario resumen con los conteos de ``processed``, ``succeeded``
            y ``failed`` para el monitoreo.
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
                log.warning("expire_trials_batch — FREE plan not found, skipping trial expiry")
                return {"processed": 0, "succeeded": 0, "failed": 0}

            subs = await sub_repo.list_expired_trials()

            if not subs:
                log.info("expire_trials_batch — no expired trials to process")
                return {"processed": 0, "succeeded": 0, "failed": 0}

            succeeded = 0
            failed = 0

            for sub in subs:
                try:
                    updated = replace(
                        sub,
                        status=SubscriptionStatus.EXPIRED,
                        plan_id=free_plan.id,
                    )
                    await sub_repo.update(updated)
                    await uow.commit()
                    log.info(
                        "expire_trials_batch — expired trial",
                        tenant_id=str(sub.tenant_id),
                        sub_id=str(sub.id),
                    )
                    succeeded += 1
                except Exception:
                    await uow.rollback()
                    log.exception(
                        "expire_trials_batch — failed for subscription",
                        tenant_id=str(sub.tenant_id),
                        sub_id=str(sub.id),
                    )
                    failed += 1

            log.info(
                "expire_trials_batch completed",
                processed=len(subs),
                succeeded=succeeded,
                failed=failed,
            )
            return {"processed": len(subs), "succeeded": succeeded, "failed": failed}
