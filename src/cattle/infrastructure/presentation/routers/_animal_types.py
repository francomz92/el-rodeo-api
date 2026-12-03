from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from src.auth.domain.entities._user_role import UserRole
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    require_role,
)
from src.billing.infrastructure.presentation.dependencies.entitlement_dependencies import (
    require_feature,
)
from src.cattle.domain.value_objects.animal_type_value_object import (
    AnimalTypeCreateValueObject,
    AnimalTypeListQueryParamsValueObject,
    AnimalTypeUpdateValueObject,
)
from src.cattle.infrastructure.adapters.http.input.animal_type_schemas import (
    AnimalTypeCreateSchema,
    AnimalTypeListQueryParamsSchema,
    AnimalTypeUpdateSchema,
)
from src.cattle.infrastructure.adapters.http.output.animal_type_schemas import AnimalTypeSchema
from src.cattle.infrastructure.presentation.dependencies.animal_type import (
    GetCreateAnimalTypeCase,
    GetListAnimalTypeCase,
    GetUpdateAnimalTypeCase,
)

animal_type_router = APIRouter(
    prefix="/animal-types",
    responses={401: {}, 403: {}},
    # VIEWER a nivel de router + ADMIN a nivel de endpoint es defensa en profundidad
    dependencies=[require_role(UserRole.VIEWER), require_feature("cattle.read")],
)


@animal_type_router.post(
    path="",
    status_code=status.HTTP_201_CREATED,
    summary="Crear un nuevo tipo de animal en la base de datos, solo para administradores.",
    response_model=AnimalTypeSchema,
    dependencies=[require_role(UserRole.ADMIN), require_feature("cattle.write")],
)
async def create_animal_type(
    data: AnimalTypeCreateSchema,
    use_case: GetCreateAnimalTypeCase,
):
    payload = AnimalTypeCreateValueObject(**data.model_dump())
    return await use_case.execute(data=payload)


@animal_type_router.put(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    responses={404: {}},
    summary="Actualizar un tipo de animal en la base de datos, solo para administradores.",
    response_model=AnimalTypeSchema,
    dependencies=[require_role(UserRole.ADMIN), require_feature("cattle.write")],
)
async def update_animal_type(
    id: UUID,
    data: AnimalTypeUpdateSchema,
    use_case: GetUpdateAnimalTypeCase,
):
    payload = AnimalTypeUpdateValueObject(**data.model_dump())
    return await use_case.execute(id=id, data=payload)


@animal_type_router.get(
    path="",
    status_code=status.HTTP_200_OK,
    summary="Listar los tipos de animal de la base de datos.",
    response_model=list[AnimalTypeSchema],
)
async def list_animal_types(
    params: Annotated[AnimalTypeListQueryParamsSchema, Query()],
    use_case: GetListAnimalTypeCase,
):
    filters = AnimalTypeListQueryParamsValueObject(
        **params.model_dump(
            exclude_unset=True,
            exclude={"limit", "offset", "order_by"},
        )
    )
    return await use_case.execute(
        filters=filters,
        limit=params.limit,
        offset=params.offset,
        order_by=params.order_by,
    )
