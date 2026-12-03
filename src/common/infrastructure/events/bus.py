"""Implementación en memoria del event bus.

Proporciona un event bus respaldado por un dict que almacena los handlers por
tipo de evento y despacha los eventos a todos los handlers coincidentes en
orden de registro. Se admiten handlers síncronos y asíncronos: el bus
inspecciona el valor de retorno y lo espera cuando es una corrutina.

Las excepciones de los handlers se capturan de forma individual para que un
handler con error no bloquee a los demás handlers del mismo evento.
"""

from __future__ import annotations

import asyncio

from src.common.domain.events.base import DomainEvent
from src.common.domain.ports.event_bus import Handler, IEventBus
from src.common.utils import log


class InMemoryEventBus(IEventBus):
    """Event bus respaldado por un dict que admite handlers síncronos y asíncronos.

    Los handlers se almacenan por *event_type* y se invocan en orden de
    registro durante ``dispatch()``. Si un handler devuelve un awaitable, el
    bus lo espera antes de pasar al siguiente handler.

    Uso::

        bus = InMemoryEventBus()
        bus.register("animal.created", my_handler)
        bus.register("animal.created", another_handler)
        await bus.dispatch(AnimalCreated(aggregate_id=some_uuid))
    """

    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = {}

    def register(
        self,
        event_type: str,
        handler: Handler,
    ) -> None:
        """Registra un handler para un tipo de evento dado."""
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)

    async def dispatch(self, event: DomainEvent) -> None:
        """Despacha *event* a todos los handlers registrados.

        Los handlers síncronos se llaman directamente; los asíncronos se esperan.
        Si un handler lanza una excepción, esta se registra en el log y los
        handlers restantes continúan su ejecución.

        Los handlers registrados para ``"*"`` se invocan para todos los tipos de evento.
        """
        # Primero los handlers de coincidencia exacta y luego los handlers comodín ``"*"``.
        handlers = list(self._handlers.get(event.event_type, []))
        handlers.extend(self._handlers.get("*", []))
        for handler in handlers:
            try:
                result = handler(event)
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                log.exception(
                    "Handler {} failed for event {}",
                    handler.__name__,  # type: ignore
                    event.event_id,
                )
