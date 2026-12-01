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
        """Return True if the subscription is in an active or trial state."""
        return self.status in (SubscriptionStatus.ACTIVE, SubscriptionStatus.TRIAL)

    def is_expired(self, now: datetime | None = None) -> bool:
        """Return True if the subscription is expired or past its period end.

        A ``TRIAL`` row is not required to carry ``current_period_end``
        (``__post_init__`` only enforces it for ACTIVE/PAST_DUE), so its
        ``trial_end`` decides — otherwise a lapsed trial keeps granting the
        plan until the nightly batch runs. A ``TRIAL`` with neither date is
        not a valid trial and fails closed: the gate denies instead of
        granting the plan forever.

        ``now`` is the reference instant. Callers that already read the
        subscription from the database pass the database clock captured in
        that same read, so the request-time gate and the nightly batch judge
        the row against one time source instead of two.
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
        """Return True if the subscription can be cancelled."""
        return self.status not in (SubscriptionStatus.CANCELED, SubscriptionStatus.EXPIRED)

    def mark_as_canceled(self) -> "SubscriptionEntity":
        """Return a new SubscriptionEntity with status set to CANCELED."""
        from dataclasses import replace

        return replace(
            self,
            status=SubscriptionStatus.CANCELED,
            canceled_at=get_current_datetime(),
        )
