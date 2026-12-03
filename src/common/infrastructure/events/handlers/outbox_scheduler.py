"""Handler que encola en el outbox del UoW cualquier evento de dominio despachado.

Registrar este handler para todos los tipos de evento, de modo que los eventos
despachados a través del bus queden persistidos en la tabla ``event_outbox``
durante el siguiente commit del UoW.
"""

from src.common.application.ports.uow import IUoW
from src.common.domain.events.base import DomainEvent


class OutboxScheduler:
    """Handler que encola un evento de dominio en el outbox del UoW.

    Uso::

        bus = InMemoryEventBus()
        uow = UnitOfWork(...)
        bus.register("*", OutboxScheduler(uow))
        bus.register("animal.created", OutboxScheduler(uow))
    """

    def __init__(self, uow: IUoW) -> None:
        self._uow = uow

    def __call__(self, event: DomainEvent) -> None:
        """Añade *event* a la cola del outbox del UoW para su persistencia transaccional."""
        self._uow.add_outbox_event(event)
