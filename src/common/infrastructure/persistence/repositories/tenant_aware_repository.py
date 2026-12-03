from abc import ABC, abstractmethod
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.common.domain.exceptions import NotPermissionError


class TenantAwareRepository(ABC):
    """Base para todos los repositories acotados por tenant.

    Proporciona _filter_tenant(), que añade una cláusula WHERE tenant_id = X a
    cualquier sentencia de consulta. El acotamiento por tenant es fail-closed:
    cuando tenant_id es None, _filter_tenant lanza NotPermissionError en vez de
    devolver filas sin acotar de forma silenciosa. Usar bypass_filter=True solo
    para accesos deliberados entre tenants (super-admins, workers del sistema que
    recorren todos los tenants).

    Establecer bypass_filter=True para los superusuarios admin que necesitan
    acceso entre tenants.
    """

    def __init__(
        self,
        session: AsyncSession,
        tenant_id: UUID | None = None,
        bypass_filter: bool = False,
    ) -> None:
        self.db = session
        self._tenant_id = tenant_id
        self._bypass = bypass_filter

    @property
    @abstractmethod
    def _model(self) -> type:
        """La clase del modelo SQLAlchemy que se filtra por tenant_id."""
        ...

    def _filter_tenant(self, stmt: Any) -> Any:
        """Añade WHERE tenant_id = self._tenant_id a la sentencia.

        Fail-closed: lanzar la excepción (en vez de devolver filas sin acotar de
        forma silenciosa) evita que un token sin tenant o un worker sin contexto
        filtre datos de otros tenants. El acceso entre tenants debe concederse de
        forma explícita mediante bypass_filter.
        """
        if self._bypass:
            return stmt
        if self._tenant_id is None:
            raise NotPermissionError("Falta el contexto de tenant para operar sobre este recurso")
        return stmt.where(self._model.tenant_id == self._tenant_id)  # type: ignore
