from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from fastapi.responses import JSONResponse

from src.auth.domain.entities._user_role import UserRole
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    GetCurrentUser,
    require_role,
)
from src.billing.domain.services.quota_policy import QuotaOperation
from src.billing.infrastructure.presentation.dependencies.entitlement_dependencies import (
    require_feature,
)
from src.billing.infrastructure.presentation.dependencies.quota_dependencies import (
    require_quota,
)
from src.cattle.domain.value_objects.animal_value_object import (
    AnimalCreateValueObject,
    AnimalsListQueryParamsValueObject,
    AnimalUpdateValueObject,
)
from src.cattle.infrastructure.adapters.http.input.animal_schemas import (
    AnimalCreationSchema,
    AnimalsListQueryParamsSchema,
    AnimalUpdateSchema,
)
from src.cattle.infrastructure.adapters.http.output.animal_schemas import AnimalSchema
from src.cattle.infrastructure.presentation.dependencies.animals import (
    GetDeleteAnimalCase,
    GetListAnimalsCase,
    GetObtainAnimalCase,
    GetRegisterAnimalCase,
    GetUpdateAnimalCase,
)
from src.common.application.pagination.cursor import encode_cursor
from src.common.infrastructure.adapters.http.output.cursor_page import CursorPage

animals_router = APIRouter(
    prefix="/animals",
    responses={401: {}, 403: {}},
    dependencies=[require_role(UserRole.VIEWER), require_feature("cattle.read")],
)


@animals_router.post(
    path="",
    status_code=status.HTTP_201_CREATED,
    summary="Crear un nuevo animal en la base de datos.",
    response_model=AnimalSchema,
    responses={409: {}},
    dependencies=[
        require_role(UserRole.EDITOR),
        require_feature("cattle.write"),
        require_quota("animals", QuotaOperation.GROW),
    ],
)
async def register_animal(
    data: AnimalCreationSchema,
    current_user: GetCurrentUser,
    animal_register_use_case: GetRegisterAnimalCase,
):
    payload = AnimalCreateValueObject(
        **data.model_dump(),
        user_id=current_user.id,
        last_weight=data.initial_weight,
    )
    return await animal_register_use_case.execute(payload, current_user.tenant_id)


@animals_router.put(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    summary="Actualizar un animal en la base de datos.",
    response_model=AnimalSchema,
    responses={409: {}},
    # S9: editar los datos de un animal mantiene el uso contabilizado sin cambios
    # (``neutral``), por lo que solo se bloquea mientras el tenant está por encima
    # de su límite de plan. Un animal SOLD no puede reactivarse aquí:
    # ``AnimalEntity.can_update`` es falso para él, así que este endpoint nunca
    # puede aumentar el recuento.
    dependencies=[
        require_role(UserRole.EDITOR),
        require_feature("cattle.write"),
        require_quota("animals", QuotaOperation.NEUTRAL),
    ],
)
async def update_animal(
    id: UUID,
    data: AnimalUpdateSchema,
    current_user: GetCurrentUser,
    animal_update_use_case: GetUpdateAnimalCase,
):
    payload = AnimalUpdateValueObject(
        **data.model_dump(exclude_unset=True),
        user_id=current_user.id,
    )
    return await animal_update_use_case.execute(
        id=id,
        data=payload,
    )


@animals_router.delete(
    path="/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar un animal de la base de datos.",
    responses={404: {}, 409: {}},
    # S9/S2: eliminar un animal libera una plaza (``shrink``), por lo que es la
    # vía de escape del modo de solo lectura y nunca la bloquea la cuota.
    dependencies=[
        require_role(UserRole.ADMIN),
        require_feature("cattle.write"),
        require_quota("animals", QuotaOperation.SHRINK),
    ],
)
async def delete_animal(
    id: UUID,
    current_user: GetCurrentUser,
    animal_delete_use_case: GetDeleteAnimalCase,
):
    return await animal_delete_use_case.execute(
        id,
    )


@animals_router.get(
    path="",
    status_code=status.HTTP_200_OK,
    summary="Listar todos los animales del usuario autenticado actual en la base de datos.",
    response_model=CursorPage[AnimalSchema],
)
async def list_animals_user(
    current_user: GetCurrentUser,
    animal_list_use_case: GetListAnimalsCase,
    query_params: Annotated[AnimalsListQueryParamsSchema, Query()],
):
    filters = AnimalsListQueryParamsValueObject(
        **query_params.model_dump(
            exclude_unset=True,
            exclude={"limit", "offset", "order_by", "cursor"},
        ),
    )
    result = await animal_list_use_case.execute(
        filters=filters,
        limit=query_params.limit,
        offset=query_params.offset,
        order_by=query_params.order_by,
        cursor=query_params.cursor,
    )

    next_cursor: str | None = None
    if result.has_next and result.items:
        next_cursor = encode_cursor(str(result.items[-1].id))

    # if query_params.cursor is not None:
    # Return cursor-paginated response (bypasses response_model validation)
    validated = [AnimalSchema.model_validate(a) for a in result.items]
    page = CursorPage[AnimalSchema](
        items=validated,
        cursor=encode_cursor(str(validated[0].id)) if validated else None,
        next_cursor=next_cursor,
        total=result.total,
    )
    return JSONResponse(
        content=page.model_dump(mode="json"),
        status_code=status.HTTP_200_OK,
    )


@animals_router.get(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    summary="Obtener un animal de la base de datos.",
    response_model=AnimalSchema,
)
async def get_animal(
    id: UUID,
    current_user: GetCurrentUser,
    obtain_animal_case: GetObtainAnimalCase,
):
    return await obtain_animal_case.execute(
        id=id,
    )
