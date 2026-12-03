from fastapi import APIRouter, status

from src.auth.domain.entities._user_role import UserRole
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import require_role
from src.billing.infrastructure.presentation.dependencies.entitlement_dependencies import (
    require_feature,
)
from src.finance.infrastructure.adapters.http.output.animal_supplies_schemas import (
    AnimalSupplyParamSchema,
)
from src.finance.infrastructure.adapters.http.output.animal_supply_type_schemas import SupplyTypeSchema
from src.finance.infrastructure.presentation.dependencies.animal_supplies_dependencies import (
    GetListAnimalSuppliesParamsCase,
)
from src.finance.infrastructure.presentation.dependencies.animal_supply_type_dependencies import (
    GetListAnimalSupplyTypeParamsCase,
)

supplies_params_router = APIRouter(
    prefix="/params",
    responses={401: {}, 403: {}},
    # El VIEWER a nivel de router mantiene la paridad con los endpoints de lista hermanos
    dependencies=[require_role(UserRole.VIEWER), require_feature("finance.read")],
)


@supplies_params_router.get(
    path="/animal-supply",
    status_code=status.HTTP_200_OK,
    summary="Listar los insumos de animal como parámetros de referencia sin paginación.",
    response_model=list[AnimalSupplyParamSchema],
)
async def list_animal_supply_params(
    use_case: GetListAnimalSuppliesParamsCase,
):
    return await use_case.execute()


@supplies_params_router.get(
    path="/animal-supply-type",
    status_code=status.HTTP_200_OK,
    summary="Listar los tipos de insumo de animal como parámetros de referencia sin paginación.",
    response_model=list[SupplyTypeSchema],
)
async def list_animal_supply_type_params(
    use_case: GetListAnimalSupplyTypeParamsCase,
):
    return await use_case.execute()
