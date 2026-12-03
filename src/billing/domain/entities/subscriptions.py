from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.common.utils.date_utils import get_current_datetime


@dataclass(frozen=True)
class SubscriptionEntity:
    id: UUID
    tenant_id: UUID
    plan_id: UUID
    status: SubscriptionStatus
    current_period_start: datetime
    current_period_end: datetime | None = None
    trial_end: datetime | None = None
    canceled_at: datetime | None = None
    billing_date: datetime | None = None
    next_billing_date: datetime | None = None
    gateway_preference_id: str | None = None
    gateway_subscription_id: str | None = None
    gateway_card_id: str | None = None
    metadata: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.status in (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE) and self.current_period_end is None:
            raise ValueError(f"La suscripción {self.status.value} debe tener un current_period_end")

    def is_active(self) -> bool:
        """Devuelve True si la suscripción está activa o en estado trial."""
        return self.status in (SubscriptionStatus.ACTIVE, SubscriptionStatus.TRIAL)

    def is_expired(self, now: datetime | None = None) -> bool:
        """Devuelve True si la suscripción está vencida o pasó el fin de su período.

        Una fila ``TRIAL`` no está obligada a llevar ``current_period_end``
        (``__post_init__`` solo lo exige para ACTIVE/PAST_DUE), así que su
        ``trial_end`` decide — de lo contrario, un trial vencido seguiría
        otorgando el plan hasta que se ejecute el batch nocturno. Un ``TRIAL``
        sin ninguna de las dos fechas no es un trial válido y falla cerrado: el
        gate niega en lugar de otorgar el plan para siempre.

        ``now`` es el instante de referencia. Los llamadores que ya leyeron la
        suscripción de la base de datos pasan el reloj de la base capturado en
        esa misma lectura, de modo que el gate de tiempo de request y el batch
        nocturno juzgan la fila contra una única fuente de tiempo en lugar de dos.
        """
        reference = now if now is not None else get_current_datetime()
        if self.status in (SubscriptionStatus.EXPIRED, SubscriptionStatus.CANCELED):
            return True
        if self.status == SubscriptionStatus.TRIAL:
            if self.trial_end is None and self.current_period_end is None:
                return True
            if self.trial_end is not None and reference > self.trial_end:
                return True
        if self.current_period_end is not None and reference > self.current_period_end:
            return True
        return False

    def can_cancel(self) -> bool:
        """Devuelve True si la suscripción se puede cancelar."""
        return self.status not in (SubscriptionStatus.CANCELED, SubscriptionStatus.EXPIRED)

    def mark_as_canceled(self) -> "SubscriptionEntity":
        """Devuelve una nueva SubscriptionEntity con el estado establecido en CANCELED."""
        from dataclasses import replace

        return replace(
            self,
            status=SubscriptionStatus.CANCELED,
            canceled_at=get_current_datetime(),
        )
