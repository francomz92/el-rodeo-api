"""ChangePlanService — reglas de negocio puras para los cambios de plan de una suscripción.

Sin I/O: cada regla recibe entidades ya cargadas y o lanza una excepción o
devuelve una decisión. La orquestación vive en ``ChangePlanCase``.
"""

from decimal import Decimal

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.plans import PlanEntity
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.exceptions import PlanNotChangeableError


class ChangePlanService:
    """Reglas de negocio para cambiar el plan de una suscripción de tenant.

    Encapsula las reglas de upgrade (requiere pago) y de downgrade (cambio
    inmediato de plan_id), rechazando las transiciones inválidas.
    """

    def assert_change_allowed(self, subscription: SubscriptionEntity, new_plan_type: PlanTypeEntity) -> None:
        """Guardia: FREE no es seleccionable y TRIAL o no ACTIVE no pueden cambiar de plan.

        Raises:
            PlanNotChangeableError: Si la transición no está permitida.
        """
        # --- GUARDIA: FREE no es seleccionable ---
        if new_plan_type == PlanTypeEntity.FREE:
            raise PlanNotChangeableError("No se puede seleccionar el plan FREE")

        # --- GUARDIA: las suscripciones TRIAL no pueden cambiar de plan ---
        if subscription.status == SubscriptionStatus.TRIAL:
            raise PlanNotChangeableError(
                "Las suscripciones de prueba no pueden cambiar de plan. Completa la prueba o activa la suscripción primero."
            )

        # --- Guardia: se requiere una suscripción ACTIVE para cambiar de plan ---
        if subscription.status != SubscriptionStatus.ACTIVE:
            raise PlanNotChangeableError(
                f"La suscripción con estado '{subscription.status.value}' no puede cambiar de plan. Solo las suscripciones ACTIVE pueden cambiar de plan."
            )

    def is_same_plan(self, current_plan: PlanEntity, new_plan_type: PlanTypeEntity) -> bool:
        """Mismo plan → sin operación."""
        return current_plan.plan_type == new_plan_type

    def requires_payment(self, new_plan: PlanEntity) -> bool:
        """Plan pago (price > 0) → upgrade mediante una preferencia de la pasarela; si no, se aplica al instante."""
        return new_plan.price_monthly is not None and new_plan.price_monthly.amount > Decimal("0")
