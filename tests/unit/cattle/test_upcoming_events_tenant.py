"""Tests for upcoming events Celery task tenant iteration.

The schedule-events feature moved to the calendar bounded context; the
reminder service and notify case now live under ``src.calendar``.

Verifies:
  - CalendarEventsReminderService passes tenant_id to repository
  - NotifyUpcomingEventsCase passes tenant_id through the call chain
  - NotifyUpcomingEventsCase notifies and marks pending events as notified
"""

from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from tests.mocks import MockUoW

from src.calendar.application.services.notifications.calendar_events_reminder_service import (
    CalendarEventsReminderService,
)
from src.calendar.application.uses_cases.calendar_event_cases.notify_upcoming_events_case import (
    NotifyUpcomingEventsCase,
)
from src.calendar.domain.entities.calendar_event_entity import CalendarEventRemindedEntity
from src.calendar.domain.repositories.calendar_events_repository_port import (
    ICalendarEventRepository,
)
from src.calendar.domain.repositories.calendar_user_projection_port import (
    ICalendarUserProjectionReader,
)
from src.common.utils.date_utils import get_current_datetime


def make_calendar_event_reminded_entity(**overrides: object) -> CalendarEventRemindedEntity:
    """Build a CalendarEventRemindedEntity with realistic defaults."""
    now = get_current_datetime()
    defaults: dict = dict(
        event_id=uuid4(),
        title="Vacunación",
        description="Protocolo anual",
        start=now,
        end=now + timedelta(hours=1),
        pending=True,
        participants=[],
        participant_user_ids=[],
    )
    defaults.update(overrides)
    return CalendarEventRemindedEntity(**defaults)


class TestScheduledEventsReminderServiceTenant:
    """CalendarEventsReminderService passes tenant_id to repository."""

    def setup_method(self) -> None:
        self.service = CalendarEventsReminderService()
        self.repository = MagicMock(spec=ICalendarEventRepository)
        self.repository.get_pending_events = AsyncMock(return_value=[])
        self.user_reader = MagicMock(spec=ICalendarUserProjectionReader)
        self.user_reader.get_users_by_ids = AsyncMock(return_value={})

    async def test_get_pending_events_passes_tenant_id(self) -> None:
        """When tenant_id is provided, it's passed to repository.get_pending_events."""
        tenant_id = uuid4()

        result = await self.service.get_pending_events(
            repository=self.repository,
            user_reader=self.user_reader,
            tenant_id=tenant_id,
        )

        assert result == []
        self.repository.get_pending_events.assert_awaited_once_with(tenant_id=tenant_id)

    async def test_get_pending_events_passes_none_by_default(self) -> None:
        """When tenant_id is None, repository.get_pending_events receives None."""

        result = await self.service.get_pending_events(
            repository=self.repository,
            user_reader=self.user_reader,
        )

        assert result == []
        self.repository.get_pending_events.assert_awaited_once_with(tenant_id=None)


class TestNotifyUpcomingEventsCaseTenant:
    """NotifyUpcomingEventsCase passes tenant_id through the call chain."""

    def setup_method(self) -> None:
        self.uow = MockUoW()
        self.service = MagicMock()
        self.service.get_pending_events = AsyncMock(return_value=[])
        self.notifier = MagicMock()
        self.case = NotifyUpcomingEventsCase(
            uow=self.uow,
            service=self.service,
            notifier=self.notifier,
        )
        self.repository = self.uow.get_repository(ICalendarEventRepository)
        self.user_reader = self.uow.get_repository(ICalendarUserProjectionReader)

    async def test_execute_passes_tenant_id(self) -> None:
        """execute(tenant_id=X) passes tenant_id to service.get_pending_events."""
        tenant_id = uuid4()

        await self.case.execute(tenant_id=tenant_id)

        self.service.get_pending_events.assert_awaited_once_with(
            repository=self.repository,
            user_reader=self.user_reader,
            tenant_id=tenant_id,
        )

    async def test_execute_passes_none_by_default(self) -> None:
        """execute() passes no tenant_id (None) to service."""

        await self.case.execute()

        self.service.get_pending_events.assert_awaited_once_with(
            repository=self.repository,
            user_reader=self.user_reader,
            tenant_id=None,
        )

    async def test_execute_notifies_and_marks_pending_events(self) -> None:
        """Pending events are sent to the notifier and marked as notified."""
        first = make_calendar_event_reminded_entity()
        second = make_calendar_event_reminded_entity()
        self.service.get_pending_events.return_value = [first, second]

        await self.case.execute(tenant_id=uuid4())

        self.service.send_reminder.assert_called_once_with(
            self.notifier,
            [first, second],
        )
        assert self.repository.mark_as_notified.await_count == 2
        notified_ids = [
            call.args[0] for call in self.repository.mark_as_notified.await_args_list
        ]
        assert notified_ids == [first.event_id, second.event_id]
