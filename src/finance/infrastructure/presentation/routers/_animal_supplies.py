from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from src.auth.domain.entities._user_role import UserRole
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    GetCurrentUser,
    require_role,
)
from src.billing.infrastructure.presentation.dependencies.entitlement_dependencies import (
    require_feature,
)
from src.finance.domain.value_objects.animal_supplies_value_objects import (
    AnimalSuppliesCreateValueObject,
    AnimalSuppliesListQueryParamsValueObject,
    AnimalSuppliesUpdateValueObject,
)
from src.finance.infrastructure.adapters.http.input.animal_supplies_schemas import (
    AnimalSuppliesCreateSchema,
    AnimalSuppliesListQueryParamsSchema,
    AnimalSuppliesUpdateSchema,
)
from src.finance.infrastructure.adapters.http.output.animal_supplies_schemas import (
    AnimalSuppliesListSchema,
    AnimalSupplySchema,
)
from src.finance.infrastructure.presentation.dependencies.animal_supplies_dependencies import (
    GetAnimalSuppliesCaseDep,
    GetCreateAnimalSuppliesCase,
    GetDeleteAnimalSuppliesCase,
    GetListAnimalSuppliesCase,
    GetUpdateAnimalSuppliesCase,
)

animal_supplies_router = APIRouter(
    prefix="/animal-supplies",
    responses={401: {}, 403: {}},
    dependencies=[require_role(UserRole.VIEWER), require_feature("finance.read")],
)


@animal_supplies_router.post(
    path="",
    status_code=status.HTTP_201_CREATED,
    summary="Create an animal supply in data base",
    response_model=AnimalSupplySchema,
    dependencies=[require_role(UserRole.EDITOR), require_feature("finance.write")],
)
async def create_animal_supply(
    current_user: GetCurrentUser,
    data: AnimalSuppliesCreateSchema,
    create_animal_supply_case: GetCreateAnimalSuppliesCase,
):
    payload = AnimalSuppliesCreateValueObject(
        **data.model_dump(),
        user_id=current_user.id,
    )
    return await create_animal_supply_case.execute(payload)


@animal_supplies_router.put(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    summary="Update an animal supply in data base",
    response_model=AnimalSupplySchema,
    dependencies=[require_role(UserRole.EDITOR), require_feature("finance.write")],
)
async def update_animal_supply(
    current_user: GetCurrentUser,
    id: UUID,
    data: AnimalSuppliesUpdateSchema,
    update_animal_supply_case: GetUpdateAnimalSuppliesCase,
):
    payload = AnimalSuppliesUpdateValueObject(
        **data.model_dump(exclude_unset=True),
    )
    return await update_animal_supply_case.execute(
        id=id,
        data=payload,
    )


@animal_supplies_router.delete(
    path="/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an animal supply in data base",
    dependencies=[require_role(UserRole.ADMIN), require_feature("finance.write")],
)
async def delete_animal_supply(
    current_user: GetCurrentUser,
    id: UUID,
    delete_animal_supply_case: GetDeleteAnimalSuppliesCase,
):
    return await delete_animal_supply_case.execute(
        id=id,
    )


@animal_supplies_router.get(
    path="",
    status_code=status.HTTP_200_OK,
    summary="List all animal supplies of the current user in data base",
    response_model=AnimalSuppliesListSchema,
)
async def list_animal_supplies(
    current_user: GetCurrentUser,
    query_params: Annotated[AnimalSuppliesListQueryParamsSchema, Query()],
    list_animal_supplies_case: GetListAnimalSuppliesCase,
):
    filters = AnimalSuppliesListQueryParamsValueObject(
        **query_params.model_dump(
            exclude_unset=True,
            exclude={"limit", "offset", "order_by", "cursor"},
        )
    )
    items, total = await list_animal_supplies_case.execute(
        filters=filters,
        limit=query_params.limit,
        offset=query_params.offset,
        order_by=query_params.order_by,
    )
    return {"items": items, "total": total}


@animal_supplies_router.get(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    summary="Get an animal supply of the current user by id",
    response_model=AnimalSupplySchema,
)
async def get_animal_supply(
    current_user: GetCurrentUser,
    id: UUID,
    get_animal_supply_case: GetAnimalSuppliesCaseDep,
):
    return await get_animal_supply_case.execute(
        id=id,
    )
