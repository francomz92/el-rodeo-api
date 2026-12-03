import time
from uuid import UUID

from src.auth.application.exceptions.authentication import InvalidCredentialError
from src.auth.application.ports.token_blacklist_port import ITokenBlacklistService
from src.auth.application.ports.tokens_port import ITokenService
from src.auth.domain.repositories.refresh_token_repository_port import (
    IRefreshTokenRepository,
)
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import UnauthorizedError

# TTL por defecto cuando el token no tiene claim exp: 24 horas
# (coincide con la vida estándar del token usada en LoginUserCase)
_DEFAULT_BLACKLIST_TTL = 86400


class LogoutUserCase:
    """Encapsula la lógica para invalidar un token JWT (logout).

    Degrada de forma controlada cuando alguna de las credenciales falta o es inválida:

    1. Revoca primero el refresh token (independiente del estado del access token).
    2. Incluye en la lista negra el jti del access token durante su TTL restante
       (independiente del estado del refresh token).
    3. Revoca los registros de refresh token: todas las sesiones del usuario cuando
       ``close_all_sessions`` está activo; en caso contrario, solo el token indicado.
    """

    def __init__(
        self,
        token_service: ITokenService,
        blacklist_service: ITokenBlacklistService,
        uow: IUoW,
    ) -> None:
        self.token_service = token_service
        self.blacklist_service = blacklist_service
        self.uow = uow

    async def execute(self, token: str | None, refresh_token: str, close_all_sessions: bool = False) -> None:
        # 1. Revoca el refresh token — best effort, primero. Un access token
        #    expirado o basura nunca debe mantener vivo el refresh token
        #    después de un logout explícito.
        refresh_token_id: str | None = None
        refresh_user_id: str | None = None
        if refresh_token:
            try:
                refresh_payload = self.token_service.decode_refresh_token(refresh_token)
            except InvalidCredentialError:
                refresh_payload = None  # falta, malformado o expirado → se omite la revocación
            if refresh_payload is not None:
                refresh_token_id = refresh_payload.get("refresh_token_id") or None
                refresh_user_id = refresh_payload.get("user_id") or None

        # 2. Incluye el access token en la lista negra — best effort, independiente del
        #    estado del refresh token.
        access_user_id: str | None = None
        if token:
            try:
                payload = self.token_service.decode(token)
            except InvalidCredentialError:
                payload = None  # ya inválido → no hay nada que incluir en la lista negra
            if payload is not None:
                access_user_id = payload.get("user_id") or None
                jti = payload.get("jti")
                if not jti:
                    raise UnauthorizedError("No autorizado para realizar esta acción")

                exp = payload.get("exp")
                if exp:
                    now = time.time()
                    remaining = max(1, int(exp - now))
                else:
                    remaining = _DEFAULT_BLACKLIST_TTL

                await self.blacklist_service.blacklist(jti, remaining)

        # 3. Revoca los registros de refresh token. Se prefiere el user_id del payload
        #    de refresh; si no está, se usa el del access token.
        #    TODO: revocar todas las sesiones de los dispositivos si es necesario.
        user_id_str: str | None = refresh_user_id or access_user_id
        user_id = UUID(user_id_str) if user_id_str else None
        async with self.uow as uow:
            refresh_repo = uow.get_repository(IRefreshTokenRepository)
            if close_all_sessions and user_id is not None:
                await refresh_repo.revoke_all_user_tokens(user_id)
                await uow.commit()
            elif refresh_token_id:
                refresh_t = await refresh_repo.find_by_id(token_id=UUID(refresh_token_id))
                if refresh_t:
                    await refresh_repo.revoke_token(refresh_t)
                    await uow.commit()
