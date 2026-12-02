"""Puerto del event bus (interfaz).

Define el contrato del despacho de eventos usado por los casos de uso de dominio.
Las implementaciones se encargan del registro y del despacho de handlers, y admiten
handlers tanto sincrónicos como asincrónicos.
"""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable

from src.common.domain.events.base import DomainEvent

# Un handler puede ser sincrónico (devuelve None) o asincrónico (devuelve Awaitable).
Handler = Callable[[DomainEvent], Awaitable[None] | None]


class IEventBus(ABC):
    """Puerto para un event bus.

    Proporciona ``register()`` para asociar handlers a tipos de evento y
    ``dispatch()`` para notificar a todos los handlers de un evento dado.
    """

    @abstractmethod
    def register(
        self,
        event_type: str,
        handler: Handler,
    ) -> None:
        """Registra *handler* para que se llame cuando se despache *event_type*.

        Se pueden registrar varios handlers para el mismo tipo de evento.
        Se invocan en el orden de registro.
        """
        ...

    @abstractmethod
    async def dispatch(self, event: DomainEvent) -> None:
        """Despacha *event* a todos los handlers registrados para su tipo de evento.

        Las excepciones lanzadas por un handler individual NO DEBEN impedir la
        ejecución de los demás handlers. Si no hay handlers registrados, no hace nada.
        """
        ...
