from abc import abstractmethod
from datetime import date
from uuid import UUID

from src.common.domain.repository import IRepository
from src.finance.domain.constants.animal_supplies import UnitOfMeasurement
from src.finance.domain.entities.purchases import PurchaseEntity
from src.finance.domain.value_objects.purchase_value_objects import PurchaseCreateValueObject, PurchaseListQueryParamValueObject


class IPurchasesRepository(IRepository):
    @abstractmethod
    async def exists(self, id: UUID) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def get_by_id(self, id: UUID) -> PurchaseEntity | None:
        raise NotImplementedError

    @abstractmethod
    async def list_for_user(
        self,
        filters: PurchaseListQueryParamValueObject,
        limit: int,
        offset: int,
        order_by: str,
        cursor: str | None = None,
    ) -> tuple[list[PurchaseEntity], int, bool]:
        """Lista las compras; devuelve ``(items, total_count, has_next)``.

        Con ``cursor``, la página continúa después de ese token opaco (keyset
        sobre el id de las compras); ``total`` siempre cuenta todas las filas que
        coinciden con los filtros, independientemente del recorte por cursor.
        """
        raise NotImplementedError

    @abstractmethod
    async def create(
        self,
        user_id: UUID,
        data: PurchaseCreateValueObject,
    ) -> PurchaseEntity:
        raise NotImplementedError

    @abstractmethod
    async def update_data(
        self,
        id: UUID,
        amount: float,
        price: float,
        purchase_date: date,
        unit_price: float,
        unit_of_measurement: UnitOfMeasurement,
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    async def delete(self, id: UUID) -> None:
        raise NotImplementedError

    @abstractmethod
    async def mark_confirmed(self, id: UUID, confirmed_by: UUID) -> bool:
        """Transiciona una compra pendiente a confirmada; False si ya estaba confirmada."""
        raise NotImplementedError
