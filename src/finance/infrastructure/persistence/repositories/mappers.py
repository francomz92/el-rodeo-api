"""Constructores de entidad a partir de filas para los repositories de finance."""

from typing import cast

from sqlalchemy import RowMapping

from src.finance.domain.entities.animal_supplies import AnimalSupplyEntity, SupplyTypeEntity
from src.finance.domain.entities.purchases import PurchaseEntity


def build_animal_supply_with_type(supply_data: RowMapping) -> AnimalSupplyEntity:
    """Construye un AnimalSupplyEntity a partir del mapeo de una fila de insumo animal.

    Se espera que el mapeo contenga las columnas de AnimalSupply más las columnas
    de AnimalSupplyType unidas por outer join (``type_id``/``type_name``).
    """
    return AnimalSupplyEntity(
        id=supply_data["id"],
        tenant_id=supply_data["tenant_id"],
        created_at=supply_data["created_at"],
        name=supply_data["name"],
        amount=supply_data["amount"],
        critical_amount=supply_data["critical_amount"],
        unit_of_measurement=supply_data["unit_of_measurement"],
        description=supply_data["description"],
        type=SupplyTypeEntity(
            id=supply_data["type_id"],
            name=supply_data["type_name"],
        ),
    )


def build_supply_type(supply_data: RowMapping) -> SupplyTypeEntity:
    """Construye un SupplyTypeEntity a partir de un RowMapping de SQLAlchemy."""
    return SupplyTypeEntity(
        id=supply_data["id"],
        name=supply_data["name"],
    )


def build_purchase_with_supply(purchase_data: RowMapping) -> PurchaseEntity:
    """Construye un PurchaseEntity a partir del mapeo de una fila de compra.

    Se espera que el mapeo contenga las columnas de Purchase más las columnas
    de AnimalSupply unidas por outer join (``supply_id``/``supply_name``).
    """
    return PurchaseEntity(
        id=purchase_data["id"],
        tenant_id=purchase_data["tenant_id"],
        amount=purchase_data["amount"],
        price=purchase_data["price"],
        purchase_date=purchase_data["purchase_date"],
        unit_price=purchase_data["unit_price"],
        unit_of_measurement=purchase_data["unit_of_measurement"],
        user_id=purchase_data["user_id"],
        user_name=cast(str, None),
        supply_id=purchase_data["supply_id"],
        supply_name=purchase_data["supply_name"],
        status=purchase_data["status"],
        confirmed_at=purchase_data["confirmed_at"],
        confirmed_by=purchase_data["confirmed_by"],
    )
