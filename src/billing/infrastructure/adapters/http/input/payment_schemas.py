"""Esquemas de request para los endpoints de billing y pagos."""

from pydantic import BaseModel

from src.billing.domain.constants.plans import PlanTypeEntity


class PlanChangeSchema(BaseModel):
    """Cuerpo del request para PUT /billing/subscriptions/plan."""

    plan_type: PlanTypeEntity


class CreateSubscriptionSchema(BaseModel):
    """Cuerpo del request para POST /billing/subscriptions."""

    plan_type: PlanTypeEntity
    card_token_id: str


class UpdatePaymentMethodSchema(BaseModel):
    """Cuerpo del request para POST /billing/subscriptions/{id}/payment-method."""

    card_token_id: str
