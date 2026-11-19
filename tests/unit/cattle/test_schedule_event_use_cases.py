"""Unit tests for schedule event use cases.

The schedule-events feature moved to the calendar bounded context: the use
cases now live in ``src.calendar.application.uses_cases.calendar_event_cases``
and their domain services in
``src.calendar.domain.services.calendar_event_services``.
"""

from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

from tests.factories import make_user_entity
from tests.mocks import MockUoW

from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.calendar.application.uses_cases.calendar_event_cases.delete_calendar_event_case import (
    DeleteCalendarEventCase,
)
from src.calendar.application.uses_cases.calendar_event_cases.list_calendar_event_case import (
    ListCalendarEventsCase,
)
from src.calendar.application.uses_cases.calendar_event_cases.register_calendar_event_case import (
    RegisterCalendarEventCase,
)
from src.calendar.application.uses_cases.calendar_event_cases.update_calendar_event_case import (
    UpdateCalendarEventCase,
)
from src.calendar.domain.constants.calendar_event import CalendarEventType
from src.calendar.domain.entities.calendar_event_entity import (
    CalendarEventEntity,
    CalendarEventParticipantEntity,
)
from src.calendar.domain.entities.calendar_user_projection import CalendarUserProjection
from src.calendar.domain.events.calendar_events import CalendarEventCreated, CalendarEventUpdated
from src.calendar.domain.repositories.calendar_events_repository_port import (
    ICalendarEventRepository,
)
from src.calendar.domain.repositories.calendar_user_projection_port import (
    ICalendarUserProjectionReader,
)
from src.calendar.domain.services.calendar_event_services.delete_calendar_event_service import (
    DeleteCalendarEventService,
)
from src.calendar.domain.services.calendar_event_services.list_calendar_event_service import (
    ListCalendarEventService,
)
from src.calendar.domain.services.calendar_event_services.register_calendar_event_service import (
    RegisterCalendarEventService,
)
from src.calendar.domain.services.calendar_event_services.update_calendar_event_service import (
    UpdateCalendarEventService,
)
from src.calendar.domain.value_objects.calendar_event_value_object import (
    CalendarEventCreationValueObject,
    CalendarEventsListQueryParamsValueObject,
    CalendarEventUpdateValueObject,
)
from src.common.utils.date_utils import get_current_datetime

# ── Local factories (calendar context has no shared test factories) ──────────


def make_calendar_event_entity(**overrides: object) -> CalendarEventEntity:
    """Build a CalendarEventEntity with realistic defaults."""
    now = get_current_datetime()
    defaults: dict = dict(
        id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        created_at=now,
        title="Vacunación",
        description="Protocolo anual",
        start=now,
        end=now + timedelta(hours=1),
        pending=True,
        type=CalendarEventType.VACCINATION,
        participants=[],
        participant_user_ids=[],
    )
    defaults.update(overrides)
    return CalendarEventEntity(**defaults)


def make_calendar_event_create(**overrides: object) -> CalendarEventCreationValueObject:
    """Build a CalendarEventCreationValueObject."""
    now = get_current_datetime()
    defaults: dict = dict(
        user_id=uuid4(),
        title="Vacunación",
        description="Protocolo anual",
        start=now,
        end=now + timedelta(hours=1),
        type=CalendarEventType.VACCINATION,
        participants=[uuid4()],
        pending=True,
    )
    defaults.update(overrides)
    return CalendarEventCreationValueObject(**defaults)


def make_calendar_event_update(**overrides: object) -> CalendarEventUpdateValueObject:
    """Build a CalendarEventUpdateValueObject."""
    now = get_current_datetime()
    defaults: dict = dict(
        user_id=uuid4(),
        title="Vacunación",
        description="Protocolo anual",
        start=now,
        end=now + timedelta(hours=1),
        type=CalendarEventType.VACCINATION,
        participants=[uuid4()],
    )
    defaults.update(overrides)
    return CalendarEventUpdateValueObject(**defaults)


def make_calendar_user_projection(**overrides: object) -> CalendarUserProjection:
    """Build a CalendarUserProjection."""
    defaults: dict = dict(id=uuid4(), name="Ana Pérez", email="ana@example.com")
    defaults.update(overrides)
    return CalendarUserProjection(**defaults)


class TestRegisterCalendarEventCase:
    """RegisterCalendarEventCase creates an event via UoW and dispatches it."""

    def setup_method(self) -> None:
        self.service = RegisterCalendarEventService()
        self.uow = MockUoW()
        self.event_bus = AsyncMock()
        self.case = RegisterCalendarEventCase(
            uow=self.uow,
            service=self.service,
            event_bus=self.event_bus,
        )

    async def test_execute_creates_event_successfully(self) -> None:
        tenant_id = uuid4()
        participant_id = uuid4()
        data = make_calendar_event_create(participants=[participant_id])
        expected_entity = make_calendar_event_entity(participant_user_ids=[participant_id])
        repo = self.uow.get_repository(ICalendarEventRepository)
        repo.create.return_value = expected_entity
        user_reader = self.uow.get_repository(ICalendarUserProjectionReader)
        user_reader.get_users_by_ids.return_value = {
            participant_id: make_calendar_user_projection(id=participant_id),
        }
        user_repo = self.uow.get_repository(IUserRepository)
        user_repo.list.return_value = ([make_user_entity()], 1, False)

        result = await self.case.execute(data=data, tenant_id=tenant_id)

        assert result is expected_entity
        repo.create.assert_awaited_once_with(data)
        repo.add_participants.assert_awaited_once_with(expected_entity.id, data.participants)
        user_repo.list.assert_awaited_once_with(
            tenant_id=tenant_id,
            ids=data.participants,
            per_page=len(data.participants),
        )
        assert expected_entity.participants == [
            CalendarEventParticipantEntity(id=participant_id, name="Ana Pérez"),
        ]
        self.uow.commit.assert_awaited_once()

        # CalendarEventCreated queued on the outbox and dispatched after commit.
        (queued,) = self.uow.outbox_events
        assert isinstance(queued, CalendarEventCreated)
        assert queued.aggregate_id == expected_entity.id
        self.event_bus.dispatch.assert_awaited_once_with(queued)


class TestListCalendarEventsCase:
    """ListCalendarEventsCase lists events and resolves their participants."""

    def setup_method(self) -> None:
        self.service = ListCalendarEventService()
        self.uow = MockUoW()
        self.case = ListCalendarEventsCase(uow=self.uow, service=self.service)

    async def test_execute_returns_events(self) -> None:
        first_user_id = uuid4()
        second_user_id = uuid4()
        filters = CalendarEventsListQueryParamsValueObject()
        expected = [
            make_calendar_event_entity(participant_user_ids=[first_user_id]),
            make_calendar_event_entity(participant_user_ids=[second_user_id]),
        ]
        repo = self.uow.get_repository(ICalendarEventRepository)
        repo.list_for_user.return_value = expected
        user_reader = self.uow.get_repository(ICalendarUserProjectionReader)
        user_reader.get_users_by_ids.return_value = {
            first_user_id: make_calendar_user_projection(id=first_user_id, name="Ana Pérez"),
            second_user_id: make_calendar_user_projection(id=second_user_id, name="Bruno Díaz"),
        }

        result = await self.case.execute(filters=filters, order_by="start")

        assert result == expected
        repo.list_for_user.assert_awaited_once_with(filters=filters, order_by="start")
        assert expected[0].participants == [
            CalendarEventParticipantEntity(id=first_user_id, name="Ana Pérez"),
        ]
        assert expected[1].participants == [
            CalendarEventParticipantEntity(id=second_user_id, name="Bruno Díaz"),
        ]


class TestUpdateCalendarEventCase:
    """UpdateCalendarEventCase updates an event and dispatches it."""

    def setup_method(self) -> None:
        self.service = UpdateCalendarEventService()
        self.uow = MockUoW()
        self.event_bus = AsyncMock()
        self.case = UpdateCalendarEventCase(
            uow=self.uow,
            service=self.service,
            event_bus=self.event_bus,
        )

    async def test_execute_updates_successfully(self) -> None:
        event_id = UUID("00000000-0000-0000-0000-000000000001")
        tenant_id = uuid4()
        participant_id = uuid4()
        data = make_calendar_event_update(participants=[participant_id])
        existing = make_calendar_event_entity(
            id=event_id,
            pending=True,
            participant_user_ids=[participant_id],
        )
        repo = self.uow.get_repository(ICalendarEventRepository)
        repo.get_by_id.return_value = existing
        repo.update_data.return_value = existing
        user_reader = self.uow.get_repository(ICalendarUserProjectionReader)
        user_reader.get_users_by_ids.return_value = {
            participant_id: make_calendar_user_projection(id=participant_id),
        }
        user_repo = self.uow.get_repository(IUserRepository)
        user_repo.list.return_value = ([make_user_entity()], 1, False)

        result = await self.case.execute(id=event_id, data=data, tenant_id=tenant_id)

        assert result is existing
        repo.update_data.assert_awaited_once_with(event_id, data)
        repo.update_participants.assert_awaited_once_with(event_id, data.participants)
        self.uow.commit.assert_awaited_once()

        (queued,) = self.uow.outbox_events
        assert isinstance(queued, CalendarEventUpdated)
        assert queued.aggregate_id == event_id
        self.event_bus.dispatch.assert_awaited_once_with(queued)


class TestDeleteCalendarEventCase:
    """DeleteCalendarEventCase deletes an event."""

    def setup_method(self) -> None:
        self.service = DeleteCalendarEventService()
        self.uow = MockUoW()
        self.case = DeleteCalendarEventCase(uow=self.uow, service=self.service)

    async def test_execute_deletes_event(self) -> None:
        event_id = UUID("00000000-0000-0000-0000-000000000001")
        existing = make_calendar_event_entity(id=event_id, pending=True)
        repo = self.uow.get_repository(ICalendarEventRepository)
        repo.get_by_id.return_value = existing

        await self.case.execute(id=event_id)

        repo.delete.assert_awaited_once_with(id=event_id)
        self.uow.commit.assert_awaited_once()
