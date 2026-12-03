from datetime import timedelta
from uuid import UUID

from src.auth.application.ports.tokens_port import ITokenService
from src.auth.domain.entities import RefreshTokenEntity
from src.auth.domain.repositories.refresh_token_repository_port import (
    IRefreshTokenRepository,
)
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.auth.domain.services.authentication_services.login_user_service import LoginUserService
from src.common.application.ports.uow import IUoW
from src.common.domain.services.security import ISecurityService
from src.common.utils.date_utils import get_current_datetime


class LoginUserCase:
    def __init__(
        self,
        uow: IUoW,
        security_service: ISecurityService,
        token_service: ITokenService,
        login_service: LoginUserService,
        refresh_token_expire_days: int,
    ) -> None:
        self.uow = uow
        self.security_service = security_service
        self.token_service = token_service
        self.login_service = login_service
        self.refresh_token_expire_days = refresh_token_expire_days

    async def execute(self, dni: str, password: str) -> tuple[str, str]:
        """Autentica al usuario y devuelve (access_token, refresh_token).

        Valida las credenciales, genera ambos tokens y persiste el
        refresh token en la base de datos para soportar la rotación.
        """
        async with self.uow as uow:
            repository = uow.get_repository(IUserRepository)
            user = await self.login_service.validate_duplicate_and_get_user(dni, repository)
            await self.login_service.validate_credentials(user, password)

            # Genera el access token (15 min) con contexto de tenant
            access_token = self.token_service.generate(
                {
                    "user_id": str(user.id),
                    "tenant_id": str(user.tenant_id) if user.tenant_id else None,
                },
                exp_minutes=15,
            )

            # Genera el refresh token (7 días) con contexto de tenant
            refresh_token_raw = self.token_service.generate_refresh_token(
                user_id=str(user.id),
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
            )

            # Decodifica el refresh token para obtener sus claims para persistirlos en la DB
            refresh_payload = self.token_service.decode_refresh_token(refresh_token_raw)
            refresh_token_id_str: str = refresh_payload.get("refresh_token_id", refresh_payload.get("jti", ""))

            # Persiste la entidad del refresh token en la DB
            refresh_repo = uow.get_repository(IRefreshTokenRepository)
            entity = RefreshTokenEntity(
                id=UUID(refresh_token_id_str),
                user_id=user.id,
                token_hash=refresh_token_id_str,  # usa el ID del token como hash único (búsqueda por ID)
                family_id=UUID(refresh_payload["family_id"]),
                expires_at=get_current_datetime() + timedelta(days=self.refresh_token_expire_days),
                is_revoked=False,
            )
            await refresh_repo.save(entity)
            await uow.commit()

            return access_token, refresh_token_raw
