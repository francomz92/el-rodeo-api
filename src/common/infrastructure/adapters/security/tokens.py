from datetime import timedelta
from uuid import UUID, uuid4

import jwt as pyjwt

from src.auth.application.exceptions.authentication import InvalidCredentialError
from src.auth.application.ports.tokens_port import ITokenService
from src.auth.domain.entities import RefreshTokenEntity
from src.auth.domain.repositories.refresh_token_repository_port import (
    IRefreshTokenRepository,
)
from src.common.infrastructure.core import settings
from src.common.utils.date_utils import get_current_datetime


class TokenService(ITokenService):
    def __init__(self, secret: str, algorithm: str) -> None:
        self.secret = secret
        self.algorithm = algorithm

    # ── Métodos base ──────────────────────────────────────────────────────────

    def generate(self, data: dict, exp_minutes: int) -> str:
        payload = data.copy()
        current_datetime = get_current_datetime()
        expire_datetime = current_datetime + timedelta(minutes=exp_minutes)
        payload.update(
            {
                "jti": str(uuid4()),
                "type": "access",
                "exp": expire_datetime,
                "iat": current_datetime,
            }
        )
        return pyjwt.encode(payload, self.secret, self.algorithm)

    def decode(self, token: str):
        try:
            return pyjwt.decode(token, self.secret, [self.algorithm])
        except pyjwt.ExpiredSignatureError:
            raise InvalidCredentialError("Token expirado")
        except pyjwt.InvalidTokenError:
            raise InvalidCredentialError("Token no válido")

    # ── Métodos de refresh token ──────────────────────────────────────────────

    def generate_refresh_token(
        self,
        user_id: str,
        family_id: str | None = None,
        tenant_id: str | None = None,
    ) -> str:
        """Genera un JWT de refresh token con type='refresh' y vencimiento a 7 días.

        El token lleva un claim `refresh_token_id` que coincide con la clave
        primaria de la entidad en la base de datos, lo que permite una búsqueda
        directa sin hashing con bcrypt. Cuando se proporciona tenant_id, se
        incluye para soportar la rotación de tokens.
        """
        current_datetime = get_current_datetime()
        expire_datetime = current_datetime + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
        token_id = uuid4()
        payload: dict = {
            "user_id": user_id,
            "type": "refresh",
            "jti": str(token_id),
            "refresh_token_id": str(token_id),
            "family_id": family_id or str(uuid4()),
            "exp": expire_datetime,
            "iat": current_datetime,
        }
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        return pyjwt.encode(payload, self.secret, self.algorithm)

    def decode_refresh_token(self, token: str) -> dict:
        """Decodifica y valida un refresh token.

        Lanza InvalidCredentialError si:
        - El token está vencido
        - El token está mal formado
        - El tipo de token no es 'refresh'
        """
        try:
            payload = pyjwt.decode(token, self.secret, [self.algorithm])
        except pyjwt.ExpiredSignatureError:
            raise InvalidCredentialError("refresh_token_expired")
        except pyjwt.InvalidTokenError:
            raise InvalidCredentialError("invalid_refresh_token")

        if payload.get("type") != "refresh":
            raise InvalidCredentialError("invalid_refresh_token")

        return payload

    async def rotate_refresh_token(
        self,
        old_token: str,
        repo: IRefreshTokenRepository,
    ) -> tuple[str, str]:
        """Rota un refresh token antiguo.

        Flujo:
        1. Decodifica el token antiguo → obtiene user_id, family_id, refresh_token_id
        2. Busca el token en la base de datos por refresh_token_id
        3. Si el token ya está revocado → revoca la familia completa (detección de reutilización)
        4. Si el token está activo → lo revoca y crea un par nuevo en la misma familia
        5. Persiste la nueva entidad de token

        Devuelve las cadenas (access_token, new_refresh_token).
        Lanza InvalidCredentialError con 'token_family_revoked' si se detecta reutilización.
        """
        payload = self.decode_refresh_token(old_token)
        user_id: str = payload["user_id"]
        family_id_str: str = payload["family_id"]
        refresh_token_id_str: str = payload.get("refresh_token_id", payload["jti"])
        family_id = UUID(family_id_str)
        token_id = UUID(refresh_token_id_str)

        # Busca el token en la base de datos
        stored_entity = await repo.find_by_id(token_id)

        if stored_entity and stored_entity.is_revoked:
            # Detección de reutilización: este token ya fue rotado
            await repo.revoke_family(family_id)
            raise InvalidCredentialError("token_family_revoked")

        # Genera el nuevo par de tokens con el contexto de tenant
        token_payload: dict = {"user_id": user_id}
        if "tenant_id" in payload:
            token_payload["tenant_id"] = payload["tenant_id"]
        access_token = self.generate(
            token_payload,
            exp_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        )
        new_refresh_token = self.generate_refresh_token(
            user_id=user_id,
            family_id=family_id_str,
            tenant_id=payload.get("tenant_id"),
        )

        # Decodifica el nuevo refresh para obtener su token_id y almacenarlo
        new_payload = self.decode_refresh_token(new_refresh_token)
        new_token_id_str: str = new_payload.get("refresh_token_id", new_payload["jti"])

        # Revoca el token antiguo en la base de datos
        if stored_entity:
            await repo.revoke_token(stored_entity)

        # Persiste la nueva entidad de token
        new_entity = RefreshTokenEntity(
            id=UUID(new_token_id_str),
            user_id=UUID(user_id),
            token_hash=new_token_id_str,  # se usa el ID del token como hash único (búsqueda por ID)
            family_id=family_id,
            expires_at=get_current_datetime() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
            is_revoked=False,
        )
        await repo.save(new_entity)

        return access_token, new_refresh_token

    async def revoke_refresh_token(
        self,
        token: str,
        repo: IRefreshTokenRepository,
    ) -> None:
        """Revoca un refresh token específico decodificándolo y buscando su ID."""
        payload = self.decode_refresh_token(token)
        refresh_token_id_str: str = payload.get("refresh_token_id", payload["jti"])
        token_id = UUID(refresh_token_id_str)

        stored_entity = await repo.find_by_id(token_id)
        if stored_entity:
            await repo.revoke_token(stored_entity)

    def generate_ws_token(self, user_id: str, tenant_id: str | None = None) -> str:
        current_datetime = get_current_datetime()
        expire_datetime = current_datetime + timedelta(minutes=settings.WS_TOKEN_EXPIRE_MINUTES)
        payload: dict = {
            "user_id": user_id,
            "type": "ws",
            "purpose": "websocket",
            "jti": str(uuid4()),
            "exp": expire_datetime,
            "iat": current_datetime,
        }
        if tenant_id is not None:
            payload["tenant_id"] = tenant_id
        return pyjwt.encode(payload, self.secret, self.algorithm)

    async def revoke_user_refresh_tokens(
        self,
        user_id: UUID,
        repo: IRefreshTokenRepository,
    ) -> None:
        """Revoca TODOS los refresh tokens del usuario indicado."""
        await repo.revoke_all_user_tokens(user_id)
