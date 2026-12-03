from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from src.finance.domain.constants.animal_supplies import UnitOfMeasurement
from src.finance.infrastructure.adapters.http.output.animal_supply_type_schemas import SupplyTypeSchema


class AnimalSupplySchema(BaseModel):
    id: UUID
    name: str
    amount: float
    critical_amount: float
    unit_of_measurement: UnitOfMeasurement
    created_at: datetime
    description: str
    user_id: UUID | None = None
    type: SupplyTypeSchema

    model_config = ConfigDict(from_attributes=True)


class AnimalSuppliesListSchema(BaseModel):
    "Envoltorio offset/limit para la lista de insumos animales de finance."

    items: list[AnimalSupplySchema]
    total: int


class AnimalSupplyParamSchema(BaseModel):
    "Proyección de referencia liviana que consumen los endpoints params de los desplegables."

    id: UUID
    name: str
    unit_of_measurement: UnitOfMeasurement

    model_config = ConfigDict(from_attributes=True)
