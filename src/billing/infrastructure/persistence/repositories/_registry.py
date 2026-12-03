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
    # ``ITenantEntitlementsReader`` es un Protocol de typing (no un ABC), así que se
    # castea a la clave ABC del registro; la búsqueda es por identidad de clase.
    cast(type[IRepository], ITenantEntitlementsReader): TenantEntitlementsReader,
}
