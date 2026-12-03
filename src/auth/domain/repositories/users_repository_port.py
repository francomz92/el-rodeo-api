from abc import abstractmethod
from uuid import UUID

from src.auth.domain.entities import UserEntity
from src.auth.domain.entities._user_role import UserRole
from src.auth.domain.value_objects.user_value_object import (
    UserCreationValueObject,
    UserUpdateValueObject,
)
from src.common.domain.repository import IRepository


class IUserRepository(IRepository):
    @abstractmethod
    async def exists(self, dni: str, email: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def get_by_id(self, id: UUID) -> UserEntity | None:
        raise NotImplementedError

    @abstractmethod
    async def get_by_dni(self, dni: str) -> UserEntity | None:
        raise NotImplementedError

    @abstractmethod
    async def create(self, data: UserCreationValueObject, password: str) -> UserEntity:
        raise NotImplementedError

    @abstractmethod
    async def update_data(self, id: UUID, data: UserUpdateValueObject) -> None:
        raise NotImplementedError

    @abstractmethod
    async def update_password(self, id: UUID, password: str) -> None:
        raise NotImplementedError

    @abstractmethod
    async def update_role(self, id: UUID, role: UserRole) -> None:
        """Actualiza el rol de un usuario dado."""
        raise NotImplementedError

    @abstractmethod
    async def count_owners_by_tenant(self, tenant_id: UUID) -> int:
        """Cuenta los usuarios con rol OWNER de un tenant dado."""
        raise NotImplementedError

    @abstractmethod
    async def list(
        self,
        tenant_id: UUID,
        page: int = 1,
        per_page: int = 20,
        search: str | None = None,
        role: UserRole | None = None,
        cursor: str | None = None,
        ids: list[UUID] | None = None,
    ) -> tuple[list[UserEntity], int, bool]:
        """Lista los usuarios de un tenant con paginación y filtros opcionales de búsqueda y rol.

        Cuando se recibe *cursor*, se usa la paginación por cursor
        (``WHERE id > :cursor_id ORDER BY id ASC``) y *page*/*per_page*
        se ignoran en favor de *per_page* (límite).
        Cuando *cursor* es ``None``, se usa la paginación heredada por página/per_page.

        Devuelve ``(items, total_count, has_next)``.
        """
        raise NotImplementedError

    @abstractmethod
    async def exists_by_email_excluding_user(self, email: str, exclude_user_id: UUID) -> bool:
        """Verifica si el email existe en un usuario distinto del que se está actualizando."""
        raise NotImplementedError

    @abstractmethod
    async def get_by_id_with_tenant_check(self, user_id: UUID, tenant_id: UUID) -> UserEntity | None:
        """Obtiene un usuario por ID y devuelve None si el usuario no pertenece al tenant dado."""
        raise NotImplementedError
