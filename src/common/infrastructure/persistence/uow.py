from collections.abc import Callable
from typing import cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.common.application.ports.uow import IUoW, IUoWFactory, RepositoryType
from src.common.domain.events.base import DomainEvent
from src.common.infrastructure.persistence.connections.db import AsyncSessionMaker
from src.common.infrastructure.persistence.outbox_collector import OutboxCollector, serialize_event
from src.common.infrastructure.persistence.repositories import repositories_list
from src.common.infrastructure.persistence.repositories.audit_repository import (
    AuditRepository,
)
from src.common.infrastructure.persistence.repository_factory import RepositoryFactory
from src.common.infrastructure.persistence.tenant_context import TenantContext


def _serialize_event(event: DomainEvent) -> dict:
    """Wrapper de compatibilidad para la ubicación original del serializador del outbox."""
    return serialize_event(event)


class UnitOfWork(IUoW):
    db: AsyncSession
    audit_repository: AuditRepository

    def __init__(
        self,
        session: AsyncSession,
        tenant_id: UUID | None = None,
        bypass_filter: bool = False,
        current_user: object | None = None,
    ) -> None:
        self.db = session
        self.tenant_context = TenantContext(
            tenant_id=tenant_id,
            bypass_filter=bypass_filter,
            current_user=current_user,
        )
        self._before_commit_hooks: list[Callable[[], None]] = []
        self._outbox_collector = OutboxCollector()
        self.outbox_events = self._outbox_collector.events
        self.audit_repository = AuditRepository()

    @property
    def tenant_id(self) -> UUID | None:
        return self.tenant_context.tenant_id

    @tenant_id.setter
    def tenant_id(self, value: UUID | None) -> None:
        self.tenant_context.tenant_id = value

    @property
    def bypass_filter(self) -> bool:
        return self.tenant_context.bypass_filter

    @bypass_filter.setter
    def bypass_filter(self, value: bool) -> None:
        self.tenant_context.bypass_filter = value

    @property
    def current_user(self) -> object | None:
        return self.tenant_context.current_user

    @current_user.setter
    def current_user(self, value: object | None) -> None:
        self.tenant_context.current_user = value

    async def _do_audit_flush(self) -> None:
        """Vuelca las entradas de auditoría en cola dentro de la transacción actual."""
        if self.audit_repository.queue_length() > 0:
            conn = await self.db.connection()
            await self.audit_repository.flush(conn)

    def _flush_outbox_events(self) -> None:
        """Serializa los eventos de dominio en cola y los persiste en la tabla de outbox.

        Se llama desde ``commit()`` después del volcado de auditoría y antes de
        ``db.commit()``. Cada ``DomainEvent`` se serializa a un dict seguro para
        JSON (incluyendo los campos propios de la subclase mediante
        ``dataclasses.asdict``), se envuelve en una instancia del modelo
        ``EventOutbox`` y se añade a la sesión actual. La cola en memoria se
        vacía después de insertar todas las filas.

        Si no hay eventos en cola, no hace nada.
        """
        self._outbox_collector.flush(self.db)

    def get_repository(self, repository_type: type[RepositoryType]) -> RepositoryType:
        repository = RepositoryFactory.create(
            repository_type=repository_type,
            repositories=repositories_list,
            session=self.db,
            tenant_context=self.tenant_context,
            audit_repository=self.audit_repository,
        )
        return cast(RepositoryType, repository)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, *args, **kwargs):
        if exc_type:
            await self.rollback()
        await self.dispose()

    async def commit(self):
        """Ejecuta los hooks before_commit, vuelca la auditoría y luego hace commit.

        Los hooks se ejecutan en orden FIFO. Si algún hook lanza una excepción,
        la transacción se revierte y la excepción se propaga.
        """
        try:
            for hook in self._before_commit_hooks:
                hook()
        except Exception:
            await self.rollback()
            raise

        await self._do_audit_flush()
        self._flush_outbox_events()
        await self.db.commit()

    async def rollback(self):
        self.audit_repository.clear()
        self._outbox_collector.clear()
        await self.db.rollback()

    async def refresh(self, entity):
        await self.db.refresh(entity)

    async def dispose(self):
        await self.db.close()

    def add_before_commit_hook(self, hook: Callable[[], None]) -> None:
        """Registra un hook para que se ejecute antes de db.commit(), en orden FIFO."""
        self._before_commit_hooks.append(hook)

    def add_outbox_event(self, event: DomainEvent) -> None:
        """Encola *event* para su persistencia en el outbox transaccional."""
        self._outbox_collector.add_event(event)


class UnitOfWorkFactory(IUoWFactory):
    """Crea un UnitOfWork con su propia sesión de base de datos.

    Cada llamada a ``__call__`` crea una nueva ``AsyncSession`` mediante el
    async session maker del proyecto, lo que garantiza que el UoW devuelto
    tenga una sesión que **no** está atada a ningún ciclo de vida de request.
    """

    def __call__(self) -> UnitOfWork:
        """Crea un nuevo ``UnitOfWork`` con una sesión asíncrona nueva."""
        return UnitOfWork(session=AsyncSessionMaker())
