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
from src.market.domain.value_objects.buyer_value_objects import (
    BuyerCreateValueObject,
    BuyerListQueryParamsValueObject,
    BuyerUpdateValueObject,
)
from src.market.infrastructure.adapters.http.input.buyer_schemas import BuyerCreateSchema, BuyerListQueryParamsSchema, BuyerUpdateSchema
from src.market.infrastructure.adapters.http.output.buyer_schemas import BuyerSchema
from src.market.infrastructure.presentation.dependencies.buyer_dependencies import (
    GetBuyerCaseDep,
    GetCreateBuyerCase,
    GetDeleteBuyerCase,
    GetListBuyerCase,
    GetUpdateBuyerCase,
)

buyer_router = APIRouter(
    prefix="/buyers",
    responses={401: {}, 403: {}},
    dependencies=[require_role(UserRole.VIEWER), require_feature("market.read")],
)


@buyer_router.post(
    path="",
    status_code=status.HTTP_201_CREATED,
    summary="Crear un nuevo comprador para un usuario en la base de datos.",
    response_model=BuyerSchema,
    dependencies=[require_role(UserRole.EDITOR), require_feature("market.write")],
)
async def create_buyer(
    current_user: GetCurrentUser,
    data: BuyerCreateSchema,
    create_use_case: GetCreateBuyerCase,
):
    payload = BuyerCreateValueObject(
        **data.model_dump(),
        user_id=current_user.id,
    )
    return await create_use_case.execute(data=payload)


@buyer_router.put(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    summary="Actualizar un comprador en la base de datos.",
    response_model=BuyerSchema,
    dependencies=[require_role(UserRole.EDITOR), require_feature("market.write")],
)
async def update_buyer(
    id: UUID,
    data: BuyerUpdateSchema,
    update_use_case: GetUpdateBuyerCase,
):
    payload = BuyerUpdateValueObject(**data.model_dump(exclude_unset=True))
    return await update_use_case.execute(
        id=id,
        data=payload,
    )


@buyer_router.delete(
    path="/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar un comprador de la base de datos.",
    dependencies=[require_role(UserRole.ADMIN), require_feature("market.write")],
)
async def delete_buyer(
    id: UUID,
    delete_use_case: GetDeleteBuyerCase,
):
    await delete_use_case.execute(
        id=id,
    )


@buyer_router.get(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    summary="Obtener un comprador de la base de datos.",
    response_model=BuyerSchema,
)
async def get_buyer(
    id: UUID,
    get_use_case: GetBuyerCaseDep,
):
    return await get_use_case.execute(
        id=id,
    )


@buyer_router.get(
    path="",
    status_code=status.HTTP_200_OK,
    summary="Listar todos los compradores de un usuario de la base de datos.",
    response_model=list[BuyerSchema],
)
async def list_buyers(
    current_user: GetCurrentUser,
    filters: Annotated[BuyerListQueryParamsSchema, Query()],
    list_use_case: GetListBuyerCase,
):
    params = BuyerListQueryParamsValueObject(
        **filters.model_dump(
            exclude_unset=True,
            exclude={
                "limit",
                "offset",
                "order_by",
                "cursor",
            },
        )
    )
    return await list_use_case.execute(
        filters=params,
        limit=filters.limit,
        offset=filters.offset,
        order_by=filters.order_by,
        user_id=current_user.id,
    )
