"""AuditableRepositoryMixin — helpers de auditoría inyectables para los repositories.

Uso:
    class MyRepo(IMyRepo, TenantAwareRepository, AuditableRepositoryMixin):
        async def create(self, data):
            entity = ...
            self._audit_create("MyEntity", entity.id, model_dump(entity))
            return entity

El UnitOfWork inyecta ``audit_repository``, ``current_user`` y
``tenant_id`` en cada repository auditable después de construirlo. El mixin
pasa ``user_id`` y ``tenant_id`` a cada entrada de auditoría registrada.
"""

from uuid import UUID

from src.common.domain.repositories.audit_repository_port import IAuditRepository


class AuditableRepositoryMixin:
    """Mixin que proporciona _audit_create / _audit_update / _audit_delete.

    Establecer ``audit_repository`` (IAuditRepository | None) antes de llamar a
    estos métodos. El UnitOfWork lo inyecta, junto con ``current_user`` y
    ``tenant_id``, de forma automática después de la construcción.

    Todos los métodos son no-op cuando ``audit_repository`` es None: seguro
    para tests y mocks.
    """

    audit_repository: IAuditRepository | None = None
    current_user: object | None = None
    tenant_id: UUID | None = None

    # ── Helpers ──────────────────────────────────────────────────────────

    def _audit_context(self) -> dict:
        """Construye el dict de contexto compartido para una llamada a record()."""
        ctx: dict = {}
        if self.tenant_id is not None:
            ctx["tenant_id"] = self.tenant_id
        user_id = getattr(self.current_user, "id", None)
        if user_id is not None:
            ctx["user_id"] = user_id
        return ctx

    # ── Helpers de registro ──────────────────────────────────────────────

    def _audit_create(
        self,
        entity_type: str,
        entity_id: UUID,
        new_values: dict | None = None,
        **kwargs,
    ) -> None:
        """Registra una entrada de auditoría de tipo 'create' para la entidad dada."""
        if self.audit_repository is None:
            return
        kws = {**self._audit_context(), **kwargs}
        self.audit_repository.record(
            action="create",
            entity_type=entity_type,
            entity_id=entity_id,
            new_values=new_values,
            **kws,
        )

    def _audit_update(
        self,
        entity_type: str,
        entity_id: UUID,
        old_values: dict | None = None,
        new_values: dict | None = None,
        **kwargs,
    ) -> None:
        """Registra una entrada de auditoría de tipo 'update' para la entidad dada."""
        if self.audit_repository is None:
            return
        self.audit_repository.record(
            action="update",
            entity_type=entity_type,
            entity_id=entity_id,
            old_values=old_values,
            new_values=new_values,
            **self._audit_context(),
            **kwargs,
        )

    def _audit_delete(
        self,
        entity_type: str,
        entity_id: UUID,
        old_values: dict | None = None,
        **kwargs,
    ) -> None:
        """Registra una entrada de auditoría de tipo 'delete' para la entidad dada."""
        if self.audit_repository is None:
            return
        self.audit_repository.record(
            action="delete",
            entity_type=entity_type,
            entity_id=entity_id,
            old_values=old_values,
            **self._audit_context(),
            **kwargs,
        )
