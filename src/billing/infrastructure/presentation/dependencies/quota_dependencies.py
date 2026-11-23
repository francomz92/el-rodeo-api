"""Dependency injection wiring for billing quota enforcement.

Builds ``CheckQuotaCase`` with the request's shared unit of work and a
resolver of per-resource usage counters (odd/tasks/pro-feature-gate.md S5/S7).
Each counter is bound to the request session already held by the UoW, so the
case never opens (and disposes) a second unit of work.
"""

from typing import Annotated

from fastapi import Depends

from src.auth.infrastructure.adapters.user_usage_counter import UserUsageCounter
from src.billing.application.ports.resource_usage_counter import (
    IResourceUsageCounter,
    ResourceUsageCounterResolver,
)
from src.billing.application.uses_cases.quota_cases.check_quota_case import (
    CheckQuotaCase,
)
from src.cattle.infrastructure.adapters.animal_usage_counter import AnimalUsageCounter
from src.common.infrastructure.presentation.dependencies.uow import GetUnitOfWork


def _build_usage_counter_resolver(uow: GetUnitOfWork) -> ResourceUsageCounterResolver:
    """Bind one counter per resource to the request's shared session."""
    counters: list[IResourceUsageCounter] = [
        AnimalUsageCounter(uow.db),
        UserUsageCounter(uow.db),
    ]
    by_resource = {counter.resource: counter for counter in counters}
    return by_resource.get


def _get_check_quota_case(uow: GetUnitOfWork) -> CheckQuotaCase:
    return CheckQuotaCase(
        uow=uow,
        usage_counter_resolver=_build_usage_counter_resolver(uow),
    )


GetCheckQuotaCase = Annotated[CheckQuotaCase, Depends(_get_check_quota_case)]

__all__ = ["GetCheckQuotaCase"]
