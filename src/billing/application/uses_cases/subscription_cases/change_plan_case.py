"""ChangePlanCase — gestiona el upgrade/downgrade de plan de las suscripciones de un tenant.

Expone:
- execute: valida las reglas de negocio mediante el ChangePlanService del
  dominio, delega los upgrades a CreateCheckoutCase, aplica los downgrades de
  inmediato y devuelve (subscription, checkout_url).
"""

from dataclasses import replace
from uuid import UUID

from src.billing.application.uses_cases.plan_cases.create_checkout_case import (
    CreateCheckoutCase,
)
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.exceptions import PlanNotChangeableError
from src.billing.domain.repositories import IPlanRepository, ISubscriptionRepository
from src.billing.domain.services.subscription_services.change_plan_service import (
    ChangePlanService,
)
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import NotFoundError


class ChangePlanCase:
    """Use case que gestiona los cambios de plan de una suscripción.

    Encapsula las reglas de upgrade (requiere pago) y de downgrade (cambio
    inmediato de plan_id), rechazando las transiciones inválidas.
    """

    def __init__(
        self,
        uow: IUoW,
        service: ChangePlanService,
        create_checkout_case: CreateCheckoutCase | None,
    ) -> None:
        self.uow = uow
        self.service = service
        self.create_checkout_case = create_checkout_case

    async def execute(
        self,
        tenant_id: UUID,
        new_plan_type: PlanTypeEntity,
    ) -> tuple[SubscriptionEntity, str | None]:
        """Cambia el plan de la suscripción de un tenant.

        El comportamiento depende del tipo de plan nuevo y del estado actual de
        la suscripción:

        * **FREE**: se rechaza — solo se llega a FREE por vencimiento.
        * **Suscripción TRIAL**: se rechaza — cambiar de plan requiere activación.
        * **Mismo plan**: sin operación — devuelve ``(subscription, None)``.
        * **Upgrade** (plan pago): crea una preferencia de Checkout Pro de MP y
          devuelve ``(subscription, init_point)`` sin aplicar el cambio.
        * **Downgrade** (price = 0): actualiza de inmediato el ``plan_id`` de la
          suscripción y devuelve ``(updated_sub, None)``.

        Args:
            tenant_id: El tenant que solicita el cambio.
            new_plan_type: El tipo de plan destino.

        Returns:
            Una tupla ``(SubscriptionEntity, str | None)`` donde la cadena es la
            URL ``init_point`` de MP para los upgrades, o ``None`` en otro caso.

        Raises:
            PlanNotChangeableError: Si la transición no está permitida, el plan
                destino no existe, o se intenta un upgrade cuando la pasarela de
                pago no está configurada.
            NotFoundError: Si no existe una suscripción para el tenant, o falta la
                fila del plan actual de la suscripción.
        """
        async with self.uow as uow:
            sub_repo = uow.get_repository(ISubscriptionRepository)
            plan_repo = uow.get_repository(IPlanRepository)

            # --- Carga la suscripción actual ---
            subscription = await sub_repo.get_current_by_tenant(tenant_id)
            if subscription is None:
                raise NotFoundError(f"No existe una suscripción para el tenant {tenant_id}")

            # --- Guardias: FREE no es seleccionable, TRIAL/no ACTIVE no pueden cambiar ---
            self.service.assert_change_allowed(subscription, new_plan_type)

            # --- Determina el plan actual ---
            current_plan = await plan_repo.get_by_id(subscription.plan_id)
            if current_plan is None:
                raise NotFoundError(f"No existe el plan {subscription.plan_id}")

            # --- Mismo plan → sin operación ---
            if self.service.is_same_plan(current_plan, new_plan_type):
                return subscription, None

            # --- Carga el plan destino ---
            new_plan = await plan_repo.get_by_plan_type(new_plan_type)
            if new_plan is None:
                raise PlanNotChangeableError(f"No existe el plan: {new_plan_type.value}")

            # --- Upgrade: plan pago → crea la preferencia de MP (todavía sin aplicar) ---
            if self.service.requires_payment(new_plan):
                if self.create_checkout_case is None:
                    raise PlanNotChangeableError("La pasarela de pago no está configurada. No se puede procesar el cambio de plan.")
                # El case de checkout hace el commit del registro de pago pendiente por su cuenta.
                init_point = await self.create_checkout_case.execute(tenant_id, new_plan_type)
                return subscription, init_point

            # --- Downgrade / plan gratuito: se aplica de inmediato ---
            updated = replace(subscription, plan_id=new_plan.id)
            result = await sub_repo.update(updated)
            await uow.commit()
            return result, None
