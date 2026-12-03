"""Eventos de dominio de animales."""

from uuid import UUID

from src.common.domain.events.base import DomainEvent


class AnimalCreated(DomainEvent):
    """Se emite cuando se registra un animal nuevo en el sistema."""

    def __init__(
        self,
        aggregate_id: UUID,
        **kwargs,
    ) -> None:
        super().__init__(
            event_type="animal.created",
            aggregate_id=aggregate_id,
            **kwargs,
        )


class AnimalUpdated(DomainEvent):
    """Se emite cuando se actualiza un animal."""

    def __init__(
        self,
        aggregate_id: UUID,
        **kwargs,
    ) -> None:
        super().__init__(
            event_type="animal.updated",
            aggregate_id=aggregate_id,
            **kwargs,
        )


class AnimalDeleted(DomainEvent):
    """Se emite cuando se elimina un animal."""

    def __init__(
        self,
        aggregate_id: UUID,
        **kwargs,
    ) -> None:
        super().__init__(
            event_type="animal.deleted",
            aggregate_id=aggregate_id,
            **kwargs,
        )


class AnimalProtocolCreated(DomainEvent):
    """Se emite cuando se crea un protocolo de animal."""

    def __init__(
        self,
        aggregate_id: UUID,
        **kwargs,
    ) -> None:
        super().__init__(
            event_type="animal_protocol.created",
            aggregate_id=aggregate_id,
            **kwargs,
        )


class AnimalProtocolUpdated(DomainEvent):
    """Se emite cuando se actualiza un protocolo de animal."""

    def __init__(
        self,
        aggregate_id: UUID,
        **kwargs,
    ) -> None:
        super().__init__(
            event_type="animal_protocol.updated",
            aggregate_id=aggregate_id,
            **kwargs,
        )
