"""GetTenantCase resolves the tenant's plan from its subscription."""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.auth.application.uses_cases.tenant_cases.get_tenant_case import GetTenantCase
from src.auth.domain.repositories.tenant_plan_reader_port import ITenantPlanReader
from src.auth.domain.repositories.tenant_repository_port import ITenantRepository
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.entities import PlanEntity

pytestmark = [pytest.mark.asyncio]


def _tenant(plan_id=None):
    tenant = MagicMock()
    tenant.id = uuid4()
    tenant.plan_id = plan_id
    return tenant


async def test_plan_resolves_from_subscription() -> None:
    """The subscription is the source of truth for the current plan."""
    tenant = _tenant()  # plan_id is never written on the tenant row
    plan = PlanEntity(
        id=uuid4(),
        plan_type=PlanTypeEntity.PRO,
        name="Pro",
        description="",
        features=[],
        quotas=[],
    )

    tenant_repo = MagicMock()
    tenant_repo.get_by_id = AsyncMock(return_value=tenant)

    reader = MagicMock()
    reader.get_current_plan_for_tenant = AsyncMock(return_value=plan)

    def _get_repo(port):
        return {ITenantRepository: tenant_repo, ITenantPlanReader: reader}[port]

    uow = MagicMock()
    uow.get_repository = _get_repo
    uow.__aenter__ = AsyncMock(return_value=uow)
    uow.__aexit__ = AsyncMock(return_value=False)

    result = await GetTenantCase(uow).execute(tenant.id)

    reader.get_current_plan_for_tenant.assert_awaited_once_with(tenant.id)
    assert result.plan is plan


async def test_plan_none_when_subscription_absent() -> None:
    """A tenant without any subscription gets plan=None (no crash)."""
    tenant = _tenant()
    tenant_repo = MagicMock()
    tenant_repo.get_by_id = AsyncMock(return_value=tenant)
    reader = MagicMock()
    reader.get_current_plan_for_tenant = AsyncMock(return_value=None)

    def _get_repo(port):
        return {ITenantRepository: tenant_repo, ITenantPlanReader: reader}[port]

    uow = MagicMock()
    uow.get_repository = _get_repo
    uow.__aenter__ = AsyncMock(return_value=uow)
    uow.__aexit__ = AsyncMock(return_value=False)

    result = await GetTenantCase(uow).execute(tenant.id)

    assert result.plan is None
