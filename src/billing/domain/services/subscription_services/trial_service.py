"""TrialService — reglas puras para el ciclo de vida de una suscripción de prueba.

Aritmética de duración y construcción de entidades para trials; sin I/O.
"""

from datetime import timedelta
from uuid import UUID, uuid4

from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.plans import PlanEntity
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.common.utils.date_utils import get_current_datetime


class TrialService:
    """Construye suscripciones de prueba a partir de la duración configurada del trial."""

    def __init__(self, trial_days: int) -> None:
        self.trial_days = trial_days

    def build_trial_subscription(self, tenant_id: UUID, plan: PlanEntity) -> SubscriptionEntity:
        """Crea una SubscriptionEntity en estado TRIAL con trial_end = ahora + trial_days."""
        now = get_current_datetime()
        trial_end = now + timedelta(days=self.trial_days)

        return SubscriptionEntity(
            id=uuid4(),
            tenant_id=tenant_id,
            plan_id=plan.id,
            status=SubscriptionStatus.TRIAL,
            current_period_start=now,
            current_period_end=trial_end,
            trial_end=trial_end,
        )
