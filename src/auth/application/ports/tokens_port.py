from abc import ABC, abstractmethod
from uuid import UUID

from src.auth.domain.repositories.refresh_token_repository_port import (
    IRefreshTokenRepository,
)


class ITokenService(ABC):
    @abstractmethod
    def generate(self, data: dict, exp_minutes: int) -> str:
        """Genera un JWT con los datos indicados y el período de expiración dado."""
        raise NotImplementedError

    @abstractmethod
    def decode(self, token: str):
        """Decodifica y valida un JWT. Lanza una excepción si es inválido o expiró."""
        raise NotImplementedError

    # ── Métodos del refresh token ─────────────────────────────────────────────────

    @abstractmethod
    def generate_refresh_token(
        self,
        user_id: str,
        family_id: str | None = None,
        tenant_id: str | None = None,
    ) -> str:
        """Genera un JWT de refresh token con type='refresh', refresh_token_id,
        family_id y una expiración larga (REFRESH_TOKEN_EXPIRE_DAYS).

        El claim refresh_token_id coincide con la clave primaria de la entidad en la DB para
        la búsqueda directa sin hashing bcrypt.

        Cuando está disponible, se incluye tenant_id para que los access tokens rotados
        puedan transportar el contexto de tenant.
        """
        raise NotImplementedError

    @abstractmethod
    def decode_refresh_token(self, token: str) -> dict:
        """Decodifica y valida un refresh token. Lanza InvalidCredentialError
        si el token es inválido o expiró, o si su tipo no es 'refresh'."""
        raise NotImplementedError

    @abstractmethod
    async def rotate_refresh_token(
        self,
        old_token: str,
        repo: IRefreshTokenRepository,
    ) -> tuple[str, str]:
        """Rota un refresh token antiguo y devuelve un nuevo par (access, refresh).

        Decodifica el token antiguo, consulta su estado de revocación en la DB, crea tokens
        nuevos en la misma familia, revoca el token antiguo, persiste el nuevo y
        devuelve las nuevas cadenas (access_token, refresh_token).

        Si el token antiguo ya está revocado, revoca la familia completa
        (detección de reutilización) y lanza InvalidCredentialError.
        """
        raise NotImplementedError

    @abstractmethod
    async def revoke_refresh_token(
        self,
        token: str,
        repo: IRefreshTokenRepository,
    ) -> None:
        """Revoca un refresh token específico a partir de su cadena de token."""
        raise NotImplementedError

    @abstractmethod
    def generate_ws_token(self, user_id: str, tenant_id: str | None = None) -> str:
        """Genera un JWT de vida corta (5 min) con type='ws' y purpose='websocket'.

        Se usa exclusivamente para la autenticación por WebSocket, de modo que el access token
        principal nunca aparezca en URLs ni en parámetros de query.
        """
        raise NotImplementedError

    @abstractmethod
    async def revoke_user_refresh_tokens(
        self,
        user_id: UUID,
        repo: IRefreshTokenRepository,
    ) -> None:
        """Revoca TODOS los refresh tokens de un usuario dado."""
        raise NotImplementedError
