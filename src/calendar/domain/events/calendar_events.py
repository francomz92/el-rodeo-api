"""Eventos de dominio de Calendar."""

from uuid import UUID

from src.common.domain.events.base import DomainEvent


class CalendarEventCreated(DomainEvent):
    """Se emite cuando se crea un evento de Calendar."""

    def __init__(
        self,
        aggregate_id: UUID,
        **kwargs,
    ) -> None:
        super().__init__(
            event_type="calendar_event.created",
            aggregate_id=aggregate_id,
            **kwargs,
        )


class CalendarEventUpdated(DomainEvent):
    """Se emite cuando se actualiza un evento de Calendar."""

    def __init__(
        self,
        aggregate_id: UUID,
        **kwargs,
    ) -> None:
        super().__init__(
            event_type="calendar_event.updated",
            aggregate_id=aggregate_id,
            **kwargs,
        )


class CalendarEventDeleted(DomainEvent):
    """Se emite cuando se elimina un evento de Calendar."""

    def __init__(
        self,
        aggregate_id: UUID,
        **kwargs,
    ) -> None:
        super().__init__(
            event_type="calendar_event.deleted",
            aggregate_id=aggregate_id,
            **kwargs,
        )
