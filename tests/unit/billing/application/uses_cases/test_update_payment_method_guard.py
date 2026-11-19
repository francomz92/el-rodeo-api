"""Fase 4 (Errores) — regression tests for the billing bug fixes.

Cites odd/tasks/billing-refactor.md L14 for the intentional behavior
changes: deterministic current-subscription pick, refusing to update a
payment method on a non-gateway subscription, and "pending" no longer
mapping to TRIAL (it keeps the local status).
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from tests.mocks import MockUoW

from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.common.domain.exceptions import BusinessValidationError

pytestmark = [pytest.mark.asyncio]


def _entity(**overrides) -> SubscriptionEntity:
    now = datetime.now(tz=timezone.utc)
    defaults = dict(
        id=uuid4(),
        tenant_id=uuid4(),
        plan_id=uuid4(),
        status=SubscriptionStatus.ACTIVE,
        current_period_start=now,
        current_period_end=now + timedelta(days=20),
        gateway_subscription_id="sub-mp-1",
        gateway_card_id="card-old",
    )
    return SubscriptionEntity(**{**defaults, **overrides})


class TestUpdatePaymentMethodRefusesNonGateway:
    """A subscription without MP recurring billing must not be touched."""

    async def test_refuses_and_keeps_existing_card(self) -> None:
        subscription = _entity(gateway_subscription_id=None, gateway_card_id="card-keep")

        sub_repo = MagicMock()
        sub_repo.get_by_id = AsyncMock(return_value=subscription)
        sub_repo.update = AsyncMock()

        uow = MockUoW()
        uow.get_repository = lambda port: sub_repo

        from src.billing.application.uses_cases.subscription_cases.update_payment_method_case import (
            UpdatePaymentMethodCase,
        )

        case = UpdatePaymentMethodCase(uow=uow, gateway=MagicMock())

        with pytest.raises(BusinessValidationError, match="no está gestionada por la pasarela"):
            await case.execute(
                subscription_id=subscription.id,
                tenant_id=subscription.tenant_id,
                card_token_id="tok-new",
            )

        sub_repo.update.assert_not_awaited()
        assert subscription.gateway_card_id == "card-keep"
