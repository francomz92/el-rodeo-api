from typing import Protocol

from src.common.application.ports.uow import IUoW
from src.common.domain.ports.event_bus import IEventBus


class IPaymentEventBusFactory(Protocol):
    """Construye los buses de eventos de pago usando la unidad de trabajo activa del llamador."""

    def build(self, uow: IUoW) -> IEventBus:
        """Construye el bus de eventos con los handlers ligados a ``uow``."""
        ...
