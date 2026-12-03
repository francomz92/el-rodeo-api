from src.auth.application.ports.tokens_port import ITokenService
from src.auth.domain.repositories.refresh_token_repository_port import (
    IRefreshTokenRepository,
)
from src.common.application.ports.uow import IUoW


class RefreshTokenCase:
    """Valida un refresh token y lo rota, devolviendo un nuevo par de tokens.

    Delega la lógica real de rotación (incluida la detección de reutilización) en
    TokenService.rotate_refresh_token(), que gestiona la decodificación del JWT,
    las búsquedas en la DB y la administración de la familia de tokens.
    """

    def __init__(
        self,
        token_service: ITokenService,
        uow: IUoW,
    ) -> None:
        self.token_service = token_service
        self.uow = uow

    async def execute(self, refresh_token: str) -> tuple[str, str]:
        """Valida y rota un refresh token.

        Argumentos:
            refresh_token: La cadena JWT cruda del refresh token.

        Devuelve:
            Una tupla (new_access_token, new_refresh_token).

        Lanza:
            InvalidCredentialError: Si el token es inválido, expiró
                o forma parte de una familia revocada (detección de reutilización).
        """
        async with self.uow as uow:
            repo = uow.get_repository(IRefreshTokenRepository)
            result = await self.token_service.rotate_refresh_token(
                refresh_token,
                repo,
            )
            await uow.commit()
            return result
