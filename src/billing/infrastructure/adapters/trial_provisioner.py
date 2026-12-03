from uuid import UUID

from src.auth.application.ports.trial_provisioner import ITrialProvisioner
from src.billing.application.uses_cases.trial_cases.start_trial_case import (
    StartTrialCase,
)
from src.billing.domain.entities import PlanTypeEntity
from src.common.application.ports.uow import IUoW


class TrialProvisioner(ITrialProvisioner):
    """Adaptador de billing que provisiona trials en la transacción del llamador.

    Contrato de propiedad: el ``uow`` del llamador siempre gana. Si el caso provisto
    por DI se construyó sobre otro uow, se reconstruye sobre el uow del llamador (con
    el mismo servicio), de modo que el trial se suma a la transacción de creación del
    tenant en lugar de abrir la propia.
    """

    def __init__(self, start_trial_case: StartTrialCase) -> None:
        self.start_trial_case = start_trial_case

    async def provision_trial(self, tenant_id: UUID, uow: IUoW) -> None:
        case = self.start_trial_case
        if case.uow is not uow:
            # Se respeta la transacción del llamador: el caso debe correr sobre el uow
            # que es dueño del flujo que lo rodea (la creación del tenant).
            case = StartTrialCase(uow=uow, service=case.service)
        # I6 (L8): los trials de tenants nuevos otorgan el plan PRO. Los entitlements se
        # leen del plan en vivo en los chequeos de quota/feature; aquí no se copia nada.
        await case.execute(
            tenant_id,
            plan_type=PlanTypeEntity.PRO,
        )
