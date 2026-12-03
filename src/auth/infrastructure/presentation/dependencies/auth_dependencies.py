from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security.http import HTTPAuthorizationCredentials, HTTPBearer

from src.auth.application.services.authentication_service import AuthService
from src.auth.application.uses_cases.authentication_cases.change_password_case import ChangePasswordCase
from src.auth.application.uses_cases.authentication_cases.login_user_case import LoginUserCase
from src.auth.application.uses_cases.authentication_cases.logout_user_case import LogoutUserCase
from src.auth.application.uses_cases.authentication_cases.refresh_token_case import RefreshTokenCase
from src.auth.application.uses_cases.tenant_cases.create_tenant_case import CreateTenantCase
from src.auth.domain.entities import TenantEntity, UserEntity, UserRole
from src.auth.domain.repositories.tenant_repository_port import ITenantRepository
from src.auth.infrastructure.composition import (
    _get_auth_service,
    _get_change_password_case,
    _get_create_tenant_case,
    _get_login_user_case,
    _get_logout_user_case,
    _get_refresh_token_case,
)
from src.common.domain.exceptions import NotPermissionError, UnauthorizedError
from src.common.infrastructure.presentation.dependencies.security import GetSecurityService
from src.common.infrastructure.presentation.dependencies.uow import GetUnitOfWork

oauth2_scheme = HTTPBearer(
    scheme_name="Bearer",
    description="Bearer token for authentication.",
    auto_error=False,
)


def _get_oauth_token(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(oauth2_scheme)],
) -> HTTPAuthorizationCredentials | None:
    """Extrae el token OAuth2 del header Authorization.
    Devuelve:
        HTTPAuthorizationCredentials: Las credenciales extraídas.
    """
    if request.headers.get("x-requested-with") != "XMLHttpRequest":
        return credentials

    access_token = request.cookies.get("access_token")
    if access_token is None:
        return None

    return HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=access_token,
    )


async def _get_refresh_token(
    request: Request,
) -> str | None:
    """Extrae el refresh token del request.

    Los clientes que no son XHR lo envían en el cuerpo JSON; los clientes XHR lo llevan en la
    cookie ``refresh_token``. Un cuerpo ausente, vacío o malformado se resuelve
    como un token vacío en lugar de lanzar un error no controlado.
    """
    if request.headers.get("x-requested-with") != "XMLHttpRequest":
        try:
            data = await request.json()
        except ValueError:
            return ""
        if not isinstance(data, dict):
            return ""
        return data.get("refresh_token", "")
    return request.cookies.get("refresh_token", "")


async def _get_current_user(
    uow: GetUnitOfWork,
    auth_service: "GetAuthService",
    token: "GetOauthToken",
    security_service: GetSecurityService,
) -> UserEntity:  # type: ignore[reportInvalidTypeForm]
    if not token:
        raise UnauthorizedError("No autorizado para realizar esta acción.")
    return await auth_service.get_authenticated_user(
        uow=uow,
        token=token.credentials,
    )


async def _get_current_tenant(
    uow: GetUnitOfWork,
    auth_service: "GetAuthService",
    token: "GetOauthToken",
) -> TenantEntity:  # type: ignore[reportInvalidTypeForm]
    """Resuelve el tenant actual a partir del payload del JWT.

    Lee tenant_id del access token, carga la TenantEntity mediante
    el repository de tenants y la devuelve. Lanza UnauthorizedError si
    el token falta o no tiene tenant_id.
    """
    if not token:
        raise UnauthorizedError("No autorizado para realizar esta acción.")

    payload = auth_service.token_service.decode(token.credentials)
    tid = payload.get("tenant_id")
    if not tid:
        raise UnauthorizedError("El token no contiene información de tenant.")

    async with uow as _uow:
        repo = _uow.get_repository(ITenantRepository)
        tenant = await repo.get_by_id(UUID(tid))  # type: ignore[attr-defined]
        if not tenant:
            raise UnauthorizedError("Tenant no encontrado.")
        return tenant


def require_role(min_role: UserRole):
    """Crea un guard de Depends de FastAPI que exige un UserRole mínimo.

    Uso:
        @router.get("/protected", dependencies=[Depends(require_role(UserRole.EDITOR)])
        async def protected_endpoint(...): ...

    Lanza NotPermissionError (HTTP 403) si current_user.role.rank < min_role.rank.
    """

    async def _role_checker(current_user: GetCurrentUser) -> None:
        if current_user.role.rank < min_role.rank:
            raise NotPermissionError(
                f"No tienes permisos suficientes. Se requiere rol '{min_role.value}' o superior.",
            )

    return Depends(_role_checker)


is_authenticated_current_user = Depends(_get_current_user)

GetOauthToken = Annotated[HTTPAuthorizationCredentials | None, Depends(_get_oauth_token)]
GetRefreshToken = Annotated[str, Depends(_get_refresh_token)]
GetAuthService = Annotated[AuthService, Depends(_get_auth_service)]
GetCurrentUser = Annotated[UserEntity, Depends(_get_current_user)]
GetCurrentTenant = Annotated[TenantEntity, Depends(_get_current_tenant)]
GetCreateTenantCase = Annotated[CreateTenantCase, Depends(_get_create_tenant_case)]
GetLoginUserCase = Annotated[LoginUserCase, Depends(_get_login_user_case)]
GetChangePasswordCase = Annotated[ChangePasswordCase, Depends(_get_change_password_case)]
GetLogoutUserCase = Annotated[LogoutUserCase, Depends(_get_logout_user_case)]
GetRefreshTokenCase = Annotated[RefreshTokenCase, Depends(_get_refresh_token_case)]
