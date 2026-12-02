from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypeVar
from uuid import UUID

from src.common.domain.events.base import DomainEvent
from src.common.domain.repository import IRepository

RepositoryType = TypeVar("RepositoryType", bound=IRepository)


@dataclass
class IUoW(ABC):
    bypass_filter: bool = False
    current_user: object | None = None
    tenant_id: UUID | None = None
    outbox_events: list[DomainEvent] = field(default_factory=list)

    @abstractmethod
    async def __aenter__(self) -> "IUoW":
        """Método de entrada para el context manager asíncrono."""
        pass

    @abstractmethod
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Método de salida para el context manager asíncrono."""
        pass

    @abstractmethod
    def get_repository(self, repository_type: type[RepositoryType]) -> RepositoryType:
        raise NotImplementedError

    @abstractmethod
    async def commit(self) -> None:
        raise NotImplementedError

    @abstractmethod
    async def refresh(self, entity) -> None:
        raise NotImplementedError

    @abstractmethod
    async def rollback(self) -> None:
        raise NotImplementedError

    @abstractmethod
    async def dispose(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def add_before_commit_hook(self, hook: Callable[[], None]) -> None:
        """Registra un hook para ejecutar antes de db.commit(), en orden FIFO.

        Si algún hook lanza una excepción, se revierte la transacción y la
        excepción se propaga.
        """
        raise NotImplementedError

    @abstractmethod
    def add_outbox_event(self, event: DomainEvent) -> None:
        """Encola *event* para su persistencia en el outbox transaccional.

        El evento se vuelca en la tabla ``event_outbox`` durante ``commit()``
        y luego lo consume un forwarder en segundo plano.
        """
        raise NotImplementedError


class IUoWFactory(ABC):
    """Factory que crea una IUoW con su propia sesión de base de datos.

    Se usa cuando el trabajo necesita su propio contexto de sesión; por
    ejemplo, tareas en segundo plano, workers, o cualquier flujo que se
    ejecute fuera del ciclo de vida del request de FastAPI.

    Usage::

        uow = factory()
        async with uow:
            repo = uow.get_repository(IRepository)
            ...
            await uow.commit()
    """

    @abstractmethod
    def __call__(self) -> IUoW:
        """Crea una nueva IUoW con una sesión de base de datos nueva."""
        ...
