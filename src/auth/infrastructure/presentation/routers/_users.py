"""Router de usuarios — perfil, listado acotado por tenant, roles y exportación GDPR."""

from uuid import UUID

from fastapi import APIRouter, Query, status
from fastapi.responses import JSONResponse

from src.auth.domain.entities import UserRole
from src.auth.infrastructure.adapters.http.input.role_schemas import UpdateRoleSchema
from src.auth.infrastructure.adapters.http.input.user_schemas import (
    UpdateProfileSchema,
)
from src.auth.infrastructure.adapters.http.output.role_schemas import (
    UserRoleResponseSchema,
)
from src.auth.infrastructure.adapters.http.output.user_schemas import (
    PaginatedUsersSchema,
    UserSchema,
)
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    GetCurrentUser,
    require_role,
)
from src.auth.infrastructure.presentation.dependencies.role_dependencies import (
    GetUpdateUserRoleCase,
)
from src.auth.infrastructure.presentation.dependencies.user_dependencies import (
    GetListUsersCase,
    GetSoftDeleteUserCase,
    GetUpdateUserProfileCase,
    GetUserByIdCaseDep,
    GetUserProfileCaseDep,
)
from src.billing.domain.services.quota_policy import QuotaOperation
from src.billing.infrastructure.presentation.dependencies.quota_dependencies import (
    require_quota,
)
from src.common.application.pagination.cursor import encode_cursor
from src.common.infrastructure.adapters.http.output.cursor_page import CursorPage
from src.common.infrastructure.adapters.http.output.gdpr_schemas import (
    GDPRExportResponse,
)
from src.common.infrastructure.adapters.http.output.messages import (
    SimpleMessageSchema,
)
from src.common.infrastructure.presentation.dependencies.gdpr import (
    GetGDPRExportUserDataCase,
)

user_router = APIRouter(prefix="/users")


@user_router.get(
    path="/me",
    status_code=status.HTTP_200_OK,
    summary="Obtiene el perfil del usuario actual",
    response_model=UserSchema,
    tags=["Authentication"],
)
async def get_current_user_profile(
    current_user: GetCurrentUser,
    get_user_profile_case: GetUserProfileCaseDep,
) -> UserSchema:
    """Devuelve el perfil del usuario autenticado."""
    user = await get_user_profile_case.execute(current_user)
    return UserSchema(
        id=user.id,
        created_at=user.created_at,
        name=user.name,
        dni=user.dni,
        email=user.email,
        role=user.role.value,
        is_active=user.is_active,
        tenant_id=user.tenant_id,
    )


@user_router.put(
    path="/me",
    status_code=status.HTTP_200_OK,
    summary="Actualiza el perfil del usuario actual",
    response_model=UserSchema,
    responses={409: {}},
    # S9: editar los datos de un usuario mantiene el uso contado sin cambios (``neutral``), por lo que
    # solo se bloquea mientras el tenant está por encima de su límite de ``users``.
    dependencies=[require_quota("users", QuotaOperation.NEUTRAL)],
    tags=["Authentication"],
)
async def update_current_user_profile(
    data: UpdateProfileSchema,
    current_user: GetCurrentUser,
    update_user_profile_case: GetUpdateUserProfileCase,
) -> UserSchema:
    """Actualiza el nombre y/o el email del usuario autenticado."""
    user = await update_user_profile_case.execute(
        current_user=current_user,
        name=data.name,
        email=data.email,
    )
    return UserSchema(
        id=user.id,
        created_at=user.created_at,
        name=user.name,
        dni=user.dni,
        email=user.email,
        role=user.role.value,
        is_active=user.is_active,
        tenant_id=user.tenant_id,
    )


@user_router.put(
    path="/{user_id}/role",
    status_code=status.HTTP_200_OK,
    summary="Actualiza el rol de un usuario",
    description="Solo los usuarios con rol OWNER pueden cambiar roles. Se bloquean la autoescalada y la degradación del último OWNER.",
    response_model=UserRoleResponseSchema,
    responses={409: {}},
    # S2: un cambio de rol no agrega ni quita a nadie, por lo que es neutral y no
    # crecimiento: pasa en el límite y solo se rechaza por encima de él.
    dependencies=[require_role(UserRole.OWNER), require_quota("users", QuotaOperation.NEUTRAL)],
    tags=["Role Management"],
)
async def update_user_role(
    user_id: UUID,
    data: UpdateRoleSchema,
    current_user: GetCurrentUser,
    update_user_role_case: GetUpdateUserRoleCase,
) -> UserRoleResponseSchema:
    """Actualiza el rol de un usuario.

    Las reglas de negocio las aplica UpdateUserRoleCase:
    - Solo OWNER puede cambiar roles
    - No se puede cambiar el rol propio (prevención de autoescalada)
    - No se puede degradar al último OWNER del tenant
    - Aislamiento cross-tenant
    """
    updated_user = await update_user_role_case.execute(
        actor=current_user,
        target_user_id=user_id,
        new_role=data.role,
    )
    return UserRoleResponseSchema(
        id=updated_user.id,
        name=updated_user.name,
        dni=updated_user.dni,
        email=updated_user.email,
        role=updated_user.role.value,
    )


@user_router.get(
    path="",
    status_code=status.HTTP_200_OK,
    summary="Lista usuarios (administrador)",
    description="Requiere rol ADMIN o superior. Acotado por tenant.",
    response_model=PaginatedUsersSchema,
    dependencies=[require_role(UserRole.ADMIN)],
    tags=["Role Management"],
)
async def list_users(
    current_user: GetCurrentUser,
    list_users_case: GetListUsersCase,
    page: int = Query(default=1, ge=1, description="Número de página (obsoleto, use cursor)"),
    per_page: int = Query(default=20, ge=1, le=100, description="Elementos por página"),
    search: str | None = Query(default=None, description="Busca por nombre o email"),
    role: UserRole | None = Query(default=None, description="Filtra por rol"),
    cursor: str | None = Query(default=None, description="Cursor para la paginación basada en cursor"),
):
    """Lista los usuarios del tenant actual con paginación y filtros opcionales."""
    users, total, next_cursor = await list_users_case.execute(
        current_user=current_user,
        page=page,
        per_page=per_page,
        search=search,
        role=role,
        cursor=cursor,
    )

    if cursor is not None:
        # Devuelve el response paginado por cursor (omite la validación de response_model)
        user_items = [
            UserSchema(
                id=u.id,
                created_at=u.created_at,
                name=u.name,
                dni=u.dni,
                email=u.email,
                role=u.role.value,
                is_active=u.is_active,
                tenant_id=u.tenant_id,
            )
            for u in users
        ]
        page_data = CursorPage[UserSchema](
            items=user_items,
            cursor=encode_cursor(str(user_items[0].id), sort_value=user_items[0].created_at.isoformat()) if user_items else None,
            next_cursor=next_cursor,
            total=total,
        )
        return JSONResponse(
            content=page_data.model_dump(mode="json"),
            status_code=status.HTTP_200_OK,
        )

    return PaginatedUsersSchema(  # type: ignore[return-type]
        items=[
            UserSchema(
                id=u.id,
                created_at=u.created_at,
                name=u.name,
                dni=u.dni,
                email=u.email,
                role=u.role.value,
                is_active=u.is_active,
                tenant_id=u.tenant_id,
            )
            for u in users
        ],
        total=total,
        page=page,
        per_page=per_page,
    )


@user_router.get(
    path="/{user_id}",
    status_code=status.HTTP_200_OK,
    summary="Obtiene un usuario por ID (administrador)",
    description="Requiere rol ADMIN o superior. Acotado por tenant.",
    response_model=UserSchema,
    dependencies=[require_role(UserRole.ADMIN)],
    tags=["Role Management"],
)
async def get_user_by_id(
    user_id: UUID,
    current_user: GetCurrentUser,
    get_user_by_id_case: GetUserByIdCaseDep,
) -> UserSchema:
    """Obtiene un único usuario por ID dentro del mismo tenant."""
    user = await get_user_by_id_case.execute(
        current_user=current_user,
        target_user_id=user_id,
    )
    return UserSchema(
        id=user.id,
        created_at=user.created_at,
        name=user.name,
        dni=user.dni,
        email=user.email,
        role=user.role.value,
        is_active=user.is_active,
        tenant_id=user.tenant_id,
    )


@user_router.delete(
    path="/{user_id}",
    status_code=status.HTTP_200_OK,
    summary="Desactiva un usuario (administrador)",
    description="Requiere rol ADMIN o superior. No permite desactivar al propio usuario ni al último OWNER.",
    response_model=SimpleMessageSchema,
    # S9/S2: la desactivación libera una plaza (``shrink``), por lo que es la vía de escape
    # de usuarios del modo de solo lectura y nunca la bloquea la cuota.
    dependencies=[require_role(UserRole.ADMIN), require_quota("users", QuotaOperation.SHRINK)],
    tags=["Role Management"],
)
async def deactivate_user(
    user_id: UUID,
    current_user: GetCurrentUser,
    soft_delete_user_case: GetSoftDeleteUserCase,
) -> SimpleMessageSchema:
    """Aplica soft delete a un usuario estableciendo is_active=False."""
    await soft_delete_user_case.execute(
        current_user=current_user,
        target_user_id=user_id,
    )
    return SimpleMessageSchema(message="Usuario desactivado exitosamente")


# Endpoint de cumplimiento GDPR.
#
# Permite a los usuarios exportar sus datos (GET /users/me/export). La antigua
# ruta self-service DELETE /users/me/data está retirada: la desvinculación de datos la
# realizan los administradores del tenant mediante el flujo de soft delete protegido.
# Protegido por require_role(VIEWER) para que cualquier usuario autenticado pueda acceder
# a sus propios datos.
@user_router.get(
    path="/me/export",
    status_code=status.HTTP_200_OK,
    summary="Exporta mis datos (GDPR)",
    description=(
        "Devuelve todos los datos personales asociados al usuario actual en todos los contextos. Nunca incluye los hashes de contraseñas."
    ),
    response_model=GDPRExportResponse,
    dependencies=[require_role(UserRole.VIEWER)],
    tags=["GDPR"],
)
async def export_my_data(
    current_user: GetCurrentUser,
    gdpr_export_case: GetGDPRExportUserDataCase,
) -> GDPRExportResponse:
    """Exporta todos los datos del usuario autenticado actual."""
    data = await gdpr_export_case.execute(current_user.id)
    if data is None:
        return GDPRExportResponse()
    return GDPRExportResponse(**data)
