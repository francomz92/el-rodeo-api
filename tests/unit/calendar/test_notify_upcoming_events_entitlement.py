"""Entitlement gate tests for the upcoming-events notification case.

``odd/tasks/pro-feature-gate.md`` S1/S6/S9: the case is the single enforcement
point. It resolves the tenant's entitlements once at the start of ``execute``
and fails closed: no subscription, a non-active subscription, an absent
``calendar.write`` or ``calendar.write`` with ``enabled: false`` all mean the
tenant is skipped without raising, without sending a reminder and without
marking anything as notified. A reader error is swallowed so the worker can
keep processing the remaining tenants.

Debt: the older calendar-case tests live under ``tests/unit/cattle/``, a
pre-existing misplacement this change deliberately leaves alone.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from src.billing.application.ports.tenant_entitlements import TenantEntitlements
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.plans import FeatureEntity, PlanEntity
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.calendar.application.uses_cases.calendar_event_cases.notify_upcoming_events_case import (
    NotifyUpcomingEventsCase,
)
from src.calendar.domain.entities.calendar_event_entity import CalendarEventRemindedEntity
from src.calendar.domain.repositories.calendar_events_repository_port import (
    ICalendarEventRepository,
)
from src.common.utils.date_utils import get_current_datetime
from tests.mocks import MockUoW

CALENDAR_WRITE = "calendar.write"


def _event() -> CalendarEventRemindedEntity:
    now = get_current_datetime()
    return CalendarEventRemindedEntity(
        event_id=uuid4(),
        title="Vacunación",
        description="Protocolo anual",
        start=now,
        end=now + timedelta(hours=1),
        pending=True,
        participants=[],
        participant_user_ids=[],
    )


def _plan(features: list[FeatureEntity]) -> PlanEntity:
    return PlanEntity(
        id=uuid4(),
        plan_type=PlanTypeEntity.PRO,
        name="Pro",
        description="pro plan",
        features=features,
        quotas=[],
    )


def _subscription(
    tenant_id: UUID,
    status: SubscriptionStatus = SubscriptionStatus.ACTIVE,
) -> SubscriptionEntity:
    now = datetime.now(tz=timezone.utc)
    return SubscriptionEntity(
        id=uuid4(),
        tenant_id=tenant_id,
        plan_id=uuid4(),
        status=status,
        current_period_start=now - timedelta(days=1),
        current_period_end=now + timedelta(days=30),
    )


def _entitlements(
    tenant_id: UUID,
    features: list[FeatureEntity],
    status: SubscriptionStatus = SubscriptionStatus.ACTIVE,
) -> TenantEntitlements:
    return TenantEntitlements(
        plan=_plan(features),
        subscription=_subscription(tenant_id, status),
        evaluated_at=datetime.now(tz=timezone.utc),
    )


class _StubReader:
    """Entitlement reader double: returns a fixed value or raises on demand."""

    def __init__(
        self,
        entitlements: TenantEntitlements | None = None,
        *,
        by_tenant: dict[UUID, TenantEntitlements | None] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.entitlements = entitlements
        self.by_tenant = by_tenant
        self.error = error
        self.queried_tenant_ids: list[UUID | None] = []

    async def get_entitlements_for_tenant(
        self,
        tenant_id: UUID,
    ) -> TenantEntitlements | None:
        self.queried_tenant_ids.append(tenant_id)
        if self.error is not None:
            raise self.error
        if self.by_tenant is not None:
            return self.by_tenant.get(tenant_id)
        return self.entitlements


class _Harness:
    def __init__(self, reader: _StubReader) -> None:
        self.uow = MockUoW()
        self.service = MagicMock()
        self.service.get_pending_events = AsyncMock(return_value=[])
        self.notifier = MagicMock()
        self.case = NotifyUpcomingEventsCase(
            uow=self.uow,
            service=self.service,
            notifier=self.notifier,
            entitlements_reader=reader,
        )
        self.repository = self.uow.get_repository(ICalendarEventRepository)

    def assert_not_notified(self) -> None:
        self.service.get_pending_events.assert_not_awaited()
        self.service.send_reminder.assert_not_called()
        self.repository.mark_as_notified.assert_not_awaited()


def _assert_notified(
    harness: _Harness,
    pending: list[CalendarEventRemindedEntity],
) -> None:
    harness.service.get_pending_events.assert_awaited_once()
    harness.service.send_reminder.assert_called_once_with(harness.notifier, pending)
    notified_ids = [
        call.args[0] for call in harness.repository.mark_as_notified.await_args_list
    ]
    assert notified_ids == [event.event_id for event in pending]


class TestNotifyUpcomingEventsCaseEntitlement:
    """The case only notifies tenants entitled to ``calendar.write``."""

    async def test_disabled_calendar_write_is_not_notified(self) -> None:
        """``calendar.write`` present with ``enabled: false`` denies (S1/S9)."""
        tenant_id = uuid4()
        reader = _StubReader(
            _entitlements(tenant_id, [FeatureEntity(CALENDAR_WRITE, enabled=False)])
        )
        harness = _Harness(reader)

        await harness.case.execute(tenant_id=tenant_id)

        harness.assert_not_notified()
        assert reader.queried_tenant_ids == [tenant_id]

    async def test_tenant_without_subscription_is_not_notified(self) -> None:
        """No entitlements at all fails closed (S9)."""
        tenant_id = uuid4()
        reader = _StubReader(None)
        harness = _Harness(reader)

        await harness.case.execute(tenant_id=tenant_id)

        harness.assert_not_notified()
        assert reader.queried_tenant_ids == [tenant_id]

    @pytest.mark.parametrize(
        "status",
        [
            SubscriptionStatus.EXPIRED,
            SubscriptionStatus.CANCELED,
            SubscriptionStatus.PAST_DUE,
        ],
    )
    async def test_non_active_subscription_is_not_notified(
        self,
        status: SubscriptionStatus,
    ) -> None:
        """Entitlements are read at execution time; inactive denies (S6/S9)."""
        tenant_id = uuid4()
        reader = _StubReader(
            _entitlements(
                tenant_id,
                [FeatureEntity(CALENDAR_WRITE, enabled=True)],
                status=status,
            )
        )
        harness = _Harness(reader)

        await harness.case.execute(tenant_id=tenant_id)

        harness.assert_not_notified()

    async def test_absent_calendar_write_is_not_notified(self) -> None:
        """An absent ``calendar.write`` key denies (S1/S9)."""
        tenant_id = uuid4()
        reader = _StubReader(
            _entitlements(tenant_id, [FeatureEntity("calendar.read", enabled=True)])
        )
        harness = _Harness(reader)

        await harness.case.execute(tenant_id=tenant_id)

        harness.assert_not_notified()

    async def test_reader_error_skips_the_tenant_without_raising(self) -> None:
        """A reader failure is logged and swallowed so the batch continues (S9)."""
        tenant_id = uuid4()
        reader = _StubReader(error=RuntimeError("entitlements unavailable"))
        harness = _Harness(reader)

        await harness.case.execute(tenant_id=tenant_id)

        harness.assert_not_notified()
        assert reader.queried_tenant_ids == [tenant_id]

    async def test_entitled_tenant_is_still_notified(self) -> None:
        """Active subscription with ``calendar.write`` enabled notifies (S1/S6)."""
        tenant_id = uuid4()
        event = _event()
        harness = _Harness(_StubReader(_entitlements(tenant_id, [FeatureEntity(CALENDAR_WRITE, enabled=True)])))
        harness.service.get_pending_events.return_value = [event]

        await harness.case.execute(tenant_id=tenant_id)

        _assert_notified(harness, [event])

    async def test_denied_tenant_in_a_batch_does_not_abort_the_entitled_one(self) -> None:
        """A denied tenant then an entitled tenant in the same case still notifies."""
        denied_id = uuid4()
        entitled_id = uuid4()
        event = _event()
        reader = _StubReader(
            by_tenant={
                denied_id: _entitlements(
                    denied_id, [FeatureEntity(CALENDAR_WRITE, enabled=False)]
                ),
                entitled_id: _entitlements(
                    entitled_id, [FeatureEntity(CALENDAR_WRITE, enabled=True)]
                ),
            }
        )
        harness = _Harness(reader)
        harness.service.get_pending_events.return_value = [event]

        await harness.case.execute(tenant_id=denied_id)
        await harness.case.execute(tenant_id=entitled_id)

        _assert_notified(harness, [event])
        assert reader.queried_tenant_ids == [denied_id, entitled_id]
