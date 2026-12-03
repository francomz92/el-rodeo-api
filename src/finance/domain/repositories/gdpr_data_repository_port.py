"""Puerto de repository para las lecturas GDPR de desvinculación y exportación de datos de Finance."""

from __future__ import annotations

from abc import abstractmethod
from uuid import UUID

from src.common.domain.repository import IRepository


class IFinanceGDPRDataRepository(IRepository):
    """Acceso a datos GDPR de Finance.

    Las implementaciones operan dentro del límite transaccional de la Unit of Work
    del llamador y nunca hacen commit.
    """

    @abstractmethod
    async def unlink_user_data(self, user_id: UUID) -> None:
        """Desvincula al usuario de las filas de negocio de Finance.

        Establece ``user_id`` en NULL en las filas de ``Purchase`` y ``AnimalSupply``
        que coinciden con el usuario. Las filas se conservan.
        """
        raise NotImplementedError

    @abstractmethod
    async def fetch_purchases(self, user_id: UUID) -> list[dict]:
        """Devuelve los mapeos de todas las columnas de las filas de ``Purchase`` del usuario."""
        raise NotImplementedError

    @abstractmethod
    async def fetch_animal_supplies(self, user_id: UUID) -> list[dict]:
        """Devuelve los mapeos de todas las columnas de las filas de ``AnimalSupply`` del usuario."""
        raise NotImplementedError
