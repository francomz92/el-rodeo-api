from abc import abstractmethod
from uuid import UUID

from src.auth.domain.entities import RefreshTokenEntity
from src.common.domain.repository import IRepository


class IRefreshTokenRepository(IRepository):
    @abstractmethod
    async def save(self, token: RefreshTokenEntity) -> None:
        """Persiste una nueva entidad de refresh token."""
        raise NotImplementedError

    @abstractmethod
    async def find_by_id(self, token_id: UUID) -> RefreshTokenEntity | None:
        """Busca un token por su clave primaria (UUID). Devuelve None si no se encuentra."""
        raise NotImplementedError

    @abstractmethod
    async def find_by_token_hash(self, token_hash: str) -> RefreshTokenEntity | None:
        """Busca un token por su hash bcrypt. Devuelve None si no se encuentra."""
        raise NotImplementedError

    @abstractmethod
    async def find_by_family(self, family_id: UUID) -> list[RefreshTokenEntity]:
        """Devuelve todos los tokens que pertenecen a una familia (activos o revocados)."""
        raise NotImplementedError

    @abstractmethod
    async def revoke_token(self, token: RefreshTokenEntity) -> None:
        """Revoca un único token."""
        raise NotImplementedError

    @abstractmethod
    async def revoke_family(self, family_id: UUID) -> None:
        """Revoca todos los tokens de una familia (detección de reutilización)."""
        raise NotImplementedError

    @abstractmethod
    async def revoke_all_user_tokens(self, user_id: UUID) -> None:
        """Revoca todos los refresh tokens de un usuario (por ejemplo, al cambiar la contraseña)."""
        raise NotImplementedError
