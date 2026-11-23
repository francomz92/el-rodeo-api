"""Shared test doubles for billing plan fixtures.

The old PlanRepository served deterministic in-memory plan fixtures; the
repo is DB-backed now, so tests stub it to keep stable plan IDs and prices.
"""

from decimal import Decimal
from uuid import UUID

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.entities import PlanEntity
from src.billing.domain.value_objects import MoneyVO

# Deterministic plan IDs (the entity fixtures the old in-memory PlanRepository used to serve).
BILLING_PLAN_IDS = {
    PlanTypeEntity.FREE: UUID("86562067-bd9c-46b3-940c-efb00b051b54"),
    PlanTypeEntity.PRO: UUID("b466e7e4-bcbe-42ec-9b11-126ae8a8e69c"),
    PlanTypeEntity.ENTERPRISE: UUID("a2277a25-eeaf-40b9-9ff4-cdff37d0b53a"),
}
_BILLING_PLAN_PRICES = {
    PlanTypeEntity.FREE: None,
    PlanTypeEntity.PRO: Decimal("15000.00"),
    PlanTypeEntity.ENTERPRISE: Decimal("150000.00"),
}


def static_plan(plan_type: PlanTypeEntity) -> PlanEntity:
    price = _BILLING_PLAN_PRICES[plan_type]
    return PlanEntity(
        id=BILLING_PLAN_IDS[plan_type],
        plan_type=plan_type,
        name=plan_type.name.capitalize(),
        description=f"{plan_type.value} plan",
        features=[],
        quotas=[],
        price_monthly=MoneyVO(amount=price) if price is not None else None,
    )


class StaticPlanRepository:
    """Test double of IPlanRepository serving deterministic plan fixtures."""

    async def get_by_plan_type(self, plan_type: PlanTypeEntity) -> PlanEntity | None:
        return static_plan(plan_type)

    async def get_by_id(self, plan_id: UUID) -> PlanEntity | None:
        for plan_type, pid in BILLING_PLAN_IDS.items():
            if pid == plan_id:
                return static_plan(plan_type)
        return None
