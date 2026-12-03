"""Eventos de dominio de auth — UserRegistered."""

from uuid import UUID

from src.common.domain.events.base import DomainEvent


class UserRegistered(DomainEvent):
    """Se emite cuando un usuario nuevo se registra y se crea un tenant."""

    def __init__(
        self,
        aggregate_id: UUID,
        **kwargs,
    ) -> None:
        super().__init__(
            event_type="user.registered",
            aggregate_id=aggregate_id,
            **kwargs,
        )
