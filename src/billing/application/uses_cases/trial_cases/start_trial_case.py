"""StartTrialCase — crea un trial de duración configurable para un tenant nuevo."""

from uuid import UUID

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.repositories import IPlanRepository, ISubscriptionRepository
from src.billing.domain.services.subscription_services.trial_service import TrialService
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import DuplicatedError


class StartTrialCase:
    """Use case que crea una suscripción de prueba para un tenant nuevo.

    Se ejecuta dentro de la transacción del llamador: a propósito NO abre su
    propio límite ``async with`` ni hace commit — el llamador (la creación del
    tenant, a través de ``TrialProvisioner``) es dueño de la transacción y del
    commit.
    """

    def __init__(
        self,
        uow: IUoW,
        service: TrialService,
    ) -> None:
        self.uow = uow
        self.service = service

    async def execute(
        self,
        tenant_id: UUID,
        plan_type: PlanTypeEntity = PlanTypeEntity.PRO,
    ) -> SubscriptionEntity:
        """Crea una suscripción de prueba para el tenant indicado.

        Busca el plan por tipo, crea una suscripción en estado TRIAL con
        trial_end = ahora + la duración configurada del trial, y la persiste.
        """
        plan_repository = self.uow.get_repository(IPlanRepository)
        subscription_repository = self.uow.get_repository(ISubscriptionRepository)

        # A.15 (L15): un tenant tiene exactamente una suscripción — se hace cumplir
        # también en la ruta de escritura (la base agrega la restricción UNIQUE).
        existing = await subscription_repository.get_current_by_tenant(tenant_id)
        if existing is not None:
            raise DuplicatedError(f"El tenant {tenant_id} ya tiene una suscripción ({existing.status.value})")

        plan = await plan_repository.get_by_plan_type(plan_type)
        if plan is None:
            raise ValueError(f"No existe el plan: {plan_type.value}")

        subscription = self.service.build_trial_subscription(
            tenant_id=tenant_id,
            plan=plan,
        )

        return await subscription_repository.create(subscription)
