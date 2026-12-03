"""Router de autenticación — login, logout, refresh de tokens y cambio de contraseña."""

from fastapi import APIRouter, Request, Response, status

from src.auth.infrastructure.adapters.http.input.authentication_schemas import (
    ChangePasswordSchema,
    LoginSchema,
)
from src.auth.infrastructure.adapters.http.output.authentication_schemas import (
    LoginResponseSchema,
    RefreshResponseSchema,
    WsTokenResponse,
)
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    GetChangePasswordCase,
    GetCurrentUser,
    GetLoginUserCase,
    GetLogoutUserCase,
    GetOauthToken,
    GetRefreshToken,
    GetRefreshTokenCase,
)
from src.common.infrastructure.adapters.http.output.messages import SimpleMessageSchema
from src.common.infrastructure.adapters.security.cookies import (
    clear_auth_cookies,
    set_auth_cookies,
)
from src.common.infrastructure.core import settings
from src.common.infrastructure.presentation.dependencies.token import GetTokenService
from src.common.infrastructure.presentation.middlewares.rate_limiter import rate_limit

authentication_router = APIRouter(tags=["Authentication"])


def _is_xhr(request: Request) -> bool:
    """True solo para el marcador XHR exacto que usan los clientes web.

    Las dependencias (auth_dependencies) usan esta misma semántica de coincidencia exacta:
    cualquier valor del header distinto de "XMLHttpRequest" ("1", "xhr", ...)
    corresponde a un cliente no XHR (Bearer/token en el cuerpo).
    """
    return request.headers.get("x-requested-with") == "XMLHttpRequest"


@authentication_router.post(
    path="/login",
    status_code=status.HTTP_200_OK,
    summary="Autentica a un usuario registrado",
    description=(
        "Devuelve los tokens de access y refresh. "
        "Establece cookies HttpOnly cuando el header X-Requested-With vale XMLHttpRequest (clientes web)."
    ),
    response_model=LoginResponseSchema | SimpleMessageSchema,
)
@rate_limit("5/minute")
async def login_user(
    data: LoginSchema,
    login_user_case: GetLoginUserCase,
    request: Request,
    response: Response,
):
    """
    Autentica a un usuario registrado en el sistema.

    Devuelve:
        LoginResponseSchema: Los tokens de access y refresh solo para clientes móviles.
        - Por ejemplo:
        ```
        {"access_token": "string", "refresh_token": "string"}
        ```
        MessageSchema: Un mensaje simple que indica el éxito para los clientes web.
        - Por ejemplo:
        ```
        {"message": "string"}
        ```
    """
    access_token, refresh_token = await login_user_case.execute(
        dni=data.dni,
        password=data.password,
    )

    # Establece cookies HttpOnly para los clientes web (X-Requested-With: XMLHttpRequest)
    if _is_xhr(request):
        set_auth_cookies(response, access_token, refresh_token, settings)
        return SimpleMessageSchema(message="Sesión iniciada exitosamente")

    return LoginResponseSchema(
        access_token=access_token,
        refresh_token=refresh_token,
    )


@authentication_router.get(
    path="/ws-token",
    status_code=status.HTTP_200_OK,
    summary="Obtiene un token WebSocket de vida corta",
    description=(
        "Devuelve un JWT de 5 minutos restringido a conexiones WebSocket. "
        "Requiere autenticación mediante Bearer token. "
        "El cliente debe llamar a este endpoint justo antes de abrir un WebSocket, pasando el access_token "
        "en el header Authorization."
    ),
    response_model=WsTokenResponse,
)
@rate_limit("10/minute")
async def get_ws_token(
    current_user: GetCurrentUser,
    token_service: GetTokenService,
    request: Request,
) -> WsTokenResponse:
    """Genera un token WS de vida corta (5 min) para las notificaciones en tiempo real.

    El token devuelto tiene los claims ``type=ws`` y ``purpose=websocket`` y
    solo lo acepta el endpoint WebSocket ``/ws/notifications``.
    """
    ws_token = token_service.generate_ws_token(
        user_id=str(current_user.id),
        tenant_id=str(current_user.tenant_id) if current_user.tenant_id else None,
    )
    return WsTokenResponse(ws_token=ws_token)


@authentication_router.post(
    path="/password-change",
    status_code=status.HTTP_200_OK,
    summary="Cambia la contraseña de un usuario registrado",
    description="Requiere autenticación mediante Bearer token. Revoca todos los refresh tokens al completarse (fuerza un nuevo login).",
    response_model=SimpleMessageSchema,
)
@rate_limit("3/minute")
async def change_password(
    data: ChangePasswordSchema,
    change_password_case: GetChangePasswordCase,
    current_user: GetCurrentUser,
    request: Request,
):
    await change_password_case.execute(
        user=current_user,
        password=data.password,
        new_password=data.new_password,
        confirmed_password=data.confirmed_password,
    )
    return SimpleMessageSchema(message="Contraseña actualizada exitosamente")


@authentication_router.post(
    path="/logout",
    status_code=status.HTTP_200_OK,
    summary="Invalida el token actual (logout)",
    description=(
        "Agrega el access token a la blacklist, limpia las cookies de autenticación (clientes XHR) "
        "y revoca el refresh token recibido mientras siga vigente."
    ),
    response_model=SimpleMessageSchema,
)
async def logout_user(
    token: GetOauthToken,
    refresh_token: GetRefreshToken,
    logout_user_case: GetLogoutUserCase,
    response: Response,
    request: Request,
):  # type: ignore[reportInvalidTypeForm]
    await logout_user_case.execute(
        token.credentials if token is not None else None,
        refresh_token=refresh_token,
    )
    # Limpia las cookies de autenticación
    if _is_xhr(request):
        clear_auth_cookies(response, settings)
    return SimpleMessageSchema(message="Sesión cerrada exitosamente")


@authentication_router.post(
    path="/refresh",
    status_code=status.HTTP_200_OK,
    summary="Renueva los tokens de autenticación",
    description="Acepta un refresh token válido y devuelve un nuevo par de tokens access y refresh. "
    "El refresh token anterior se invalida (rotación). "
    "Sujeto a un rate limit de 10 por minuto por IP.",
    response_model=RefreshResponseSchema | SimpleMessageSchema,
)
@rate_limit("10/minute")
async def refresh_token(
    refresh_token: GetRefreshToken,
    refresh_token_case: GetRefreshTokenCase,
    request: Request,
    response: Response,
):
    """Refresca los tokens de access y refresh.

    El refresh token antiguo se invalida durante la rotación.
    Si la operación tiene éxito, los tokens nuevos se devuelven en el cuerpo del response.
    """
    access_token, new_refresh_token = await refresh_token_case.execute(
        refresh_token=refresh_token,
    )
    if _is_xhr(request):
        set_auth_cookies(response, access_token, new_refresh_token, settings)
        return SimpleMessageSchema(message="Token actualizado exitosamente")

    # Devuelve ambos tokens en el cuerpo del response
    return RefreshResponseSchema(
        access_token=access_token,
        refresh_token=new_refresh_token,
    )
