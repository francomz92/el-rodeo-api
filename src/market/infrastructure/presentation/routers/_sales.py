from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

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
from src.market.domain.value_objects.sale_value_objects import (
    SaleCreateValueObject,
    SaleListQueryParamsValueObject,
    SaleUpdateValueObject,
)
from src.market.infrastructure.adapters.http.input.sale_schemas import (
    SaleCreateSchema,
    SaleListQueryParamsSchema,
    SaleUpdateSchema,
)
from src.market.infrastructure.adapters.http.output.sale_schemas import SaleSchema
from src.market.infrastructure.presentation.dependencies.sale_dependencies import (
    GetCreateSaleCase,
    GetDeleteSaleCase,
    GetListSaleCase,
    GetSaleCaseDep,
    GetUpdateSaleCase,
)

sale_router = APIRouter(
    prefix="/sales",
    responses={401: {}, 403: {}},
    dependencies=[require_role(UserRole.VIEWER), require_feature("market.read")],
)


@sale_router.post(
    path="",
    status_code=status.HTTP_201_CREATED,
    summary="Crear una nueva venta en la base de datos.",
    response_model=SaleSchema,
    responses={409: {}},
    # S9: vender un animal lo mueve a SOLD, que es la operación ``shrink``
    # del agregado ``animals``. Es la salida del modo de solo lectura (S2),
    # por lo que su gate de cuota nunca bloquea; la clasificación se monta
    # aquí para que el inventario pueda demostrar que esta escritura es una
    # reducción y no una vía de crecimiento abierta en silencio.
    dependencies=[
        require_role(UserRole.EDITOR),
        require_feature("market.write"),
        require_quota("animals", QuotaOperation.SHRINK),
    ],
)
async def create_sale(
    current_user: GetCurrentUser,
    data: SaleCreateSchema,
    create_use_case: GetCreateSaleCase,
):
    payload = SaleCreateValueObject(
        **data.model_dump(),
        user_id=current_user.id,
    )
    return await create_use_case.execute(data=payload)


@sale_router.put(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    summary="Actualizar una venta en la base de datos.",
    response_model=SaleSchema,
    dependencies=[require_role(UserRole.EDITOR), require_feature("market.write")],
)
async def update_sale(
    id: UUID,
    data: SaleUpdateSchema,
    update_use_case: GetUpdateSaleCase,
):
    payload = SaleUpdateValueObject(**data.model_dump(exclude_unset=True))
    return await update_use_case.execute(
        id=id,
        data=payload,
    )


@sale_router.delete(
    path="/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar una venta de la base de datos.",
    dependencies=[require_role(UserRole.ADMIN), require_feature("market.write")],
)
async def delete_sale(
    id: UUID,
    delete_use_case: GetDeleteSaleCase,
):
    await delete_use_case.execute(
        id=id,
    )


@sale_router.get(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    summary="Obtener una venta de la base de datos.",
    response_model=SaleSchema,
)
async def get_sale(
    id: UUID,
    get_use_case: GetSaleCaseDep,
):
    return await get_use_case.execute(
        id=id,
    )


@sale_router.get(
    path="",
    status_code=status.HTTP_200_OK,
    summary="Listar todas las ventas de un usuario de la base de datos.",
    response_model=list[SaleSchema],
)
async def list_sale(
    current_user: GetCurrentUser,
    filters: Annotated[SaleListQueryParamsSchema, Query()],
    list_use_case: GetListSaleCase,
):
    params = SaleListQueryParamsValueObject(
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
