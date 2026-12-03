from abc import abstractmethod
from uuid import UUID

from src.cattle.domain.constants.animal import AnimalStatus
from src.cattle.domain.entities.animal_entity import AnimalEntity
from src.cattle.domain.value_objects.animal_value_object import (
    AnimalCreateValueObject,
    AnimalsListQueryParamsValueObject,
    AnimalUpdateValueObject,
)
from src.common.domain.repository import IRepository


class IAnimalsRepository(IRepository):
    @abstractmethod
    async def exists(
        self,
        id: UUID | None = None,
        type_id: UUID | None = None,
        caravana: str | None = None,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def get_by_id(self, id: UUID, lock: bool = False) -> AnimalEntity | None:
        raise NotImplementedError

    @abstractmethod
    async def get_by_caravana(self, caravana: str) -> AnimalEntity | None:
        raise NotImplementedError

    @abstractmethod
    async def list_for_user(
        self,
        filters: AnimalsListQueryParamsValueObject,
        limit: int,
        offset: int,
        order_by: str,
        cursor: str | None = None,
    ) -> tuple[list[AnimalEntity], int, bool]:
        """Lista los animales que coinciden con los filtros, con paginación.

        Cuando se proporciona *cursor*, se usa la paginación por cursor
        (``WHERE id > :cursor_id ORDER BY id ASC``) y se ignora el offset.
        Cuando *cursor* es ``None``, se usa la paginación heredada por offset/limit.

        Devuelve ``(items, total_count, has_next)``.
        ``has_next`` es ``True`` cuando hay más elementos después de la página devuelta
        (solo en modo cursor; siempre ``False`` cuando cursor es ``None``).
        """
        raise NotImplementedError

    @abstractmethod
    async def create(self, data: AnimalCreateValueObject) -> AnimalEntity:
        raise NotImplementedError

    @abstractmethod
    async def update_data(self, id: UUID, data: AnimalUpdateValueObject) -> AnimalEntity:
        raise NotImplementedError

    @abstractmethod
    async def update_status(self, id: UUID, status: AnimalStatus) -> None:
        # TODO: sin uso — eliminar si no aparece ningún llamador después de la refactorización
        raise NotImplementedError

    @abstractmethod
    async def delete(self, id: UUID) -> None:
        raise NotImplementedError
