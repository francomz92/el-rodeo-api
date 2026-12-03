from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from fastapi.responses import JSONResponse

from src.auth.domain.entities._user_role import UserRole
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    GetCurrentUser,
    require_role,
)
from src.billing.infrastructure.presentation.dependencies.entitlement_dependencies import (
    require_feature,
)
from src.common.application.pagination.cursor import encode_cursor
from src.common.infrastructure.adapters.http.output.cursor_page import CursorPage
from src.finance.domain.constants.purchases import PurchaseStatus
from src.finance.domain.value_objects.purchase_value_objects import (
    PurchaseCreateValueObject,
    PurchaseListQueryParamValueObject,
)
from src.finance.infrastructure.adapters.http.input.purchase_schemas import (
    PurchaseCreateSchema,
    PurchaseListQueryParamsSchema,
)
from src.finance.infrastructure.adapters.http.output.purchase_schemas import PurchaseSchema
from src.finance.infrastructure.presentation.dependencies.purchase_dependencies import (
    GetConfirmPurchaseCase,
    GetCreatePurchaseCase,
    GetDeletePurchaseCase,
    GetListPurchaseCase,
    GetPurchaseCaseDep,
)

purchase_router = APIRouter(
    prefix="/purchases",
    responses={401: {}, 403: {}},
    dependencies=[require_role(UserRole.VIEWER), require_feature("finance.read")],
)


@purchase_router.post(
    path="",
    status_code=status.HTTP_201_CREATED,
    summary="Crear una nueva compra del usuario en la base de datos.",
    response_model=PurchaseSchema,
    dependencies=[require_role(UserRole.EDITOR), require_feature("finance.write")],
)
async def create_purchase(
    current_user: GetCurrentUser,
    data: PurchaseCreateSchema,
    create_purchase_case: GetCreatePurchaseCase,
):
    payload = PurchaseCreateValueObject(
        **data.model_dump(),
        user_id=current_user.id,
        status=PurchaseStatus.PENDING,
    )
    return await create_purchase_case.execute(payload)


@purchase_router.post(
    path="/{id}/confirm",
    status_code=status.HTTP_200_OK,
    summary="Confirmar una compra pendiente y sumar su monto al stock del insumo.",
    response_model=PurchaseSchema,
    dependencies=[require_role(UserRole.EDITOR), require_feature("finance.write")],
)
async def confirm_purchase(
    id: UUID,
    current_user: GetCurrentUser,
    confirm_purchase_case: GetConfirmPurchaseCase,
):
    return await confirm_purchase_case.execute(id=id, user_id=current_user.id)


@purchase_router.delete(
    path="/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar una compra del usuario de la base de datos.",
    dependencies=[require_role(UserRole.EDITOR), require_feature("finance.write")],
)
async def delete_purchase(
    id: UUID,
    current_user: GetCurrentUser,
    delete_purchase_case: GetDeletePurchaseCase,
):
    return await delete_purchase_case.execute(id=id, user_role_rank=current_user.role.rank)


@purchase_router.get(
    path="",
    status_code=status.HTTP_200_OK,
    summary="Obtener todas las compras del usuario de la base de datos.",
    response_model=CursorPage[PurchaseSchema],
)
async def get_purchases(
    current_user: GetCurrentUser,
    filters: Annotated[PurchaseListQueryParamsSchema, Query()],
    list_purchases_case: GetListPurchaseCase,
):
    payload = PurchaseListQueryParamValueObject(
        **filters.model_dump(
            exclude_unset=True,
            exclude={"limit", "offset", "order_by", "cursor"},
        )
    )
    result = await list_purchases_case.execute(
        filters=payload,
        limit=filters.limit,
        offset=filters.offset,
        order_by=filters.order_by,
        cursor=filters.cursor,
    )

    # Emite next_cursor siempre que haya página siguiente, sin importar el
    # cursor entrante: la primera página también debe llevar la continuación.
    next_cursor: str | None = None
    if result.has_next and result.items:
        next_cursor = encode_cursor(str(result.items[-1].id))

    # Devuelve una respuesta paginada por cursor (evita la validación de response_model)
    validated = [PurchaseSchema.model_validate(p) for p in result.items]
    page = CursorPage[PurchaseSchema](
        items=validated,
        cursor=encode_cursor(str(validated[0].id)) if validated else None,
        next_cursor=next_cursor,
        total=result.total,
    )
    return JSONResponse(
        content=page.model_dump(mode="json"),
        status_code=status.HTTP_200_OK,
    )


@purchase_router.get(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    summary="Obtener una compra del usuario de la base de datos.",
    response_model=PurchaseSchema,
)
async def get_purchase(
    id: UUID,
    current_user: GetCurrentUser,
    get_purchase_case: GetPurchaseCaseDep,
):
    return await get_purchase_case.execute(id)
