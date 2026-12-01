from typing import cast
from uuid import UUID

from sqlalchemy import RowMapping, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.billing.application.ports.tenant_entitlements import (
    ITenantEntitlementsReader,
    TenantEntitlements,
)
from src.billing.infrastructure.persistence.models import Plan
from src.billing.infrastructure.persistence.models._subscriptions import Subscription
from src.billing.infrastructure.persistence.repositories.mappers import (
    build_plan,
    build_subscription,
)


class TenantEntitlementsReader(ITenantEntitlementsReader):
    """Resolve the tenant's plan and subscription in a single JOIN.

    Mirrors ``TenantPlanReader``: it starts from the tenant's latest
    subscription (``current_period_start`` desc, limit 1) and joins the plan,
    but it also returns the subscription row so the gate can decide from the
    subscription's status without a second round trip (S6).
    """

    #: Subscription columns selected alongside the plan, prefixed to avoid the
    #: ``id``/audit-column collision with the joined plan row.
    _SUB_COLUMNS = (
        Subscription.id,
        Subscription.tenant_id,
        Subscription.plan_id,
        Subscription.status,
        Subscription.current_period_start,
        Subscription.current_period_end,
        Subscription.trial_end,
        Subscription.canceled_at,
        Subscription.subscription_metadata,
        Subscription.gateway_preference_id,
        Subscription.gateway_subscription_id,
        Subscription.billing_date,
        Subscription.next_billing_date,
        Subscription.gateway_card_id,
    )

    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def get_entitlements_for_tenant(self, tenant_id: UUID) -> TenantEntitlements | None:
        stmt = (
            select(
                *Plan.__table__.columns,
                *(column.label(f"sub_{column.key}") for column in self._SUB_COLUMNS),
                func.now().label("db_now"),
            )
            .join(Subscription, Subscription.plan_id == Plan.id)
            .where(Subscription.tenant_id == tenant_id)
            .order_by(Subscription.current_period_start.desc())
            .limit(1)
        )
        row = (await self.db.execute(stmt)).mappings().one_or_none()
        if row is None:
            return None
        subscription_row = {column.key: row[f"sub_{column.key}"] for column in self._SUB_COLUMNS}
        return TenantEntitlements(
            plan=build_plan(row),
            subscription=build_subscription(cast(RowMapping, subscription_row)),
            evaluated_at=row["db_now"],
        )
