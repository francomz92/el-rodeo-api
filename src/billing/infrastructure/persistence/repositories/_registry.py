from typing import cast

from src.auth.domain.repositories.tenant_plan_reader_port import ITenantPlanReader
from src.billing.application.ports.tenant_entitlements import ITenantEntitlementsReader
from src.billing.domain.repositories import IPaymentRepository, IPlanRepository, ISubscriptionRepository
from src.billing.infrastructure.persistence.repositories import PlanRepository
from src.billing.infrastructure.persistence.repositories.payments import (
    PaymentRepository,
)
from src.billing.infrastructure.persistence.repositories.subscriptions import (
    SubscriptionRepository,
)
from src.billing.infrastructure.persistence.repositories.tenant_entitlements_reader import (
    TenantEntitlementsReader,
)
from src.billing.infrastructure.persistence.repositories.tenant_plan_reader import (
    TenantPlanReader,
)
from src.common.domain.repository import IRepository

repositories_list: dict[type[IRepository], type[IRepository]] = {
    IPaymentRepository: PaymentRepository,
    ISubscriptionRepository: SubscriptionRepository,
    IPlanRepository: PlanRepository,
    ITenantPlanReader: TenantPlanReader,
    # ``ITenantEntitlementsReader`` is a typing Protocol (not an ABC), so it is
    # cast to the registry's ABC-typed key; lookup is by class identity.
    cast(type[IRepository], ITenantEntitlementsReader): TenantEntitlementsReader,
}
