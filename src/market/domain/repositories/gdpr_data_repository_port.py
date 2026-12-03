"""Puerto de repository para las lecturas de exportación y la desvinculación de datos GDPR del contexto Market."""

from __future__ import annotations

from abc import abstractmethod
from uuid import UUID

from src.common.domain.repository import IRepository


class IMarketGDPRDataRepository(IRepository):
    """Acceso a datos GDPR del contexto Market.

    Las implementaciones operan dentro del límite transaccional de la Unit of
    Work de quien invoca y nunca hacen commit.
    """

    @abstractmethod
    async def unlink_user_data(self, user_id: UUID) -> None:
        """Desvincula al usuario de las filas de negocio del contexto Market.

        Asigna ``user_id`` a NULL en las filas de ``Buyer`` y ``Sale`` que
        corresponden al usuario. Las filas se conservan.
        """
        raise NotImplementedError

    @abstractmethod
    async def fetch_buyers(self, user_id: UUID) -> list[dict]:
        """Devuelve los mapeos de todas las columnas de las filas de ``Buyer`` del usuario."""
        raise NotImplementedError

    @abstractmethod
    async def fetch_sales(self, user_id: UUID) -> list[dict]:
        """Devuelve los mapeos de todas las columnas de las filas de ``Sale`` del usuario."""
        raise NotImplementedError
