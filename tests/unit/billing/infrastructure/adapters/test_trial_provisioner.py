"""TrialProvisioner grants the PRO plan inside the caller's transaction."""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.billing.application.uses_cases.trial_cases.start_trial_case import (
    StartTrialCase,
)
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.infrastructure.adapters.trial_provisioner import TrialProvisioner

pytestmark = [pytest.mark.asyncio]


def _case_with_uow(uow):
    """Build a StartTrialCase whose execute() is observable."""
    case = StartTrialCase(uow=uow, service=MagicMock())
    case.execute = AsyncMock()
    return case


async def test_provision_trial_grants_pro_plan() -> None:
    """I6/L8: new-tenant trials grant the PRO plan, not FREE."""
    uow = MagicMock()
    case = _case_with_uow(uow)
    provisioner = TrialProvisioner(start_trial_case=case)

    await provisioner.provision_trial(uuid4(), uow)

    assert case.execute.await_args.kwargs["plan_type"] is PlanTypeEntity.PRO


async def test_provision_trial_honours_caller_uow() -> None:
    """The case must run on the uow that owns the tenant-creation flow."""
    caller_uow = MagicMock()
    di_uow = MagicMock()
    case = _case_with_uow(di_uow)
    rebuilt = _case_with_uow(caller_uow)

    provisioner = TrialProvisioner(start_trial_case=case)
    # Patch the case class so the rebuild is observable
    import src.billing.infrastructure.adapters.trial_provisioner as mod

    original = mod.StartTrialCase
    mod.StartTrialCase = lambda *, uow, service: rebuilt
    try:
        await provisioner.provision_trial(uuid4(), caller_uow)
    finally:
        mod.StartTrialCase = original

    rebuilt.execute.assert_awaited_once()
