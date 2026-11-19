"""Factory helpers for finance domain objects (Purchase, AnimalSupply, SupplyType)."""

from typing import Any
from uuid import uuid4

from faker import Faker

from src.finance.domain.constants.animal_supplies import UnitOfMeasurement
from src.finance.domain.constants.purchases import PurchaseStatus
from src.finance.domain.entities.animal_supplies import AnimalSupplyEntity, SupplyTypeEntity
from src.finance.domain.entities.purchases import PurchaseEntity
from src.finance.domain.value_objects.animal_supplies_value_objects import (
    AnimalSuppliesCreateValueObject as AnimalSuppliesCreateVO,
    AnimalSuppliesListQueryParamsValueObject as AnimalSuppliesListParamsVO,
    AnimalSuppliesUpdateValueObject as AnimalSuppliesUpdateVO,
)
from src.finance.domain.value_objects.animal_supply_type_value_objects import (
    AnimalSupplyTypeCreateValueObject as SupplyTypeCreateVO,
    AnimalSupplyTypeListQueryParamsValueObject as SupplyTypeListParamsVO,
    AnimalSupplyTypeUpdateValueObject as SupplyTypeUpdateVO,
)
from src.finance.domain.value_objects.purchase_value_objects import (
    PurchaseCreateValueObject as PurchaseCreateVO,
    PurchaseListQueryParamValueObject as PurchaseListParamsVO,
)

_faker = Faker()


def make_purchase_create(**overrides: Any) -> PurchaseCreateVO:
    """Build a PurchaseCreateValueObject."""
    defaults = dict(
        user_id=uuid4(),
        supply_id=uuid4(),
        amount=round(float(_faker.pydecimal(min_value=1, max_value=100, right_digits=2)), 2),
        price=round(float(_faker.pydecimal(min_value=100, max_value=5000, right_digits=2)), 2),
        purchase_date=_faker.date_between(start_date="-1m", end_date="today"),
        unit_price=round(float(_faker.pydecimal(min_value=10, max_value=500, right_digits=2)), 2),
        unit_of_measurement=UnitOfMeasurement.KILOGRAMS,
        status=PurchaseStatus.PENDING,
    )
    defaults.update(overrides)
    return PurchaseCreateVO(**defaults)


def make_purchase_entity(**overrides: Any) -> PurchaseEntity:
    """Build a PurchaseEntity with realistic defaults."""
    defaults = dict(
        id=uuid4(),
        tenant_id=uuid4(),
        amount=round(float(_faker.pydecimal(min_value=1, max_value=100, right_digits=2)), 2),
        price=round(float(_faker.pydecimal(min_value=100, max_value=5000, right_digits=2)), 2),
        purchase_date=_faker.date_between(start_date="-1m", end_date="today"),
        unit_price=round(float(_faker.pydecimal(min_value=10, max_value=500, right_digits=2)), 2),
        unit_of_measurement=UnitOfMeasurement.KILOGRAMS,
        user_id=uuid4(),
        user_name=_faker.name(),
        supply_id=uuid4(),
        supply_name=_faker.unique.word(),
    )
    defaults.update(overrides)
    return PurchaseEntity(**defaults)


def make_purchase_list_params(**overrides: Any) -> PurchaseListParamsVO:
    """Build PurchaseListQueryParamValueObject."""
    defaults: dict[str, Any] = {}
    defaults.update(overrides)
    return PurchaseListParamsVO(**defaults)


# ── Animal Supplies ──────────────────────────────────────────────────────


def make_animal_supply_create(**overrides: Any) -> AnimalSuppliesCreateVO:
    """Build an AnimalSuppliesCreateValueObject."""
    defaults = dict(
        type_id=uuid4(),
        user_id=uuid4(),
        name=_faker.unique.word(),
        amount=round(float(_faker.pydecimal(min_value=50, max_value=500, right_digits=2)), 2),
        critical_amount=round(float(_faker.pydecimal(min_value=5, max_value=25, right_digits=2)), 2),
        unit_of_measurement=UnitOfMeasurement.KILOGRAMS,
        description=_faker.sentence(nb_words=6),
    )
    defaults.update(overrides)
    return AnimalSuppliesCreateVO(**defaults)


def make_animal_supply_entity(**overrides: Any) -> AnimalSupplyEntity:
    """Build an AnimalSupplyEntity with realistic defaults."""
    defaults = dict(
        id=uuid4(),
        tenant_id=uuid4(),
        name=_faker.unique.word(),
        amount=round(float(_faker.pydecimal(min_value=50, max_value=500, right_digits=2)), 2),
        critical_amount=round(float(_faker.pydecimal(min_value=5, max_value=25, right_digits=2)), 2),
        unit_of_measurement=UnitOfMeasurement.KILOGRAMS,
        description=_faker.sentence(nb_words=6),
    )
    defaults.update(overrides)
    return AnimalSupplyEntity(**defaults)


def make_animal_supply_update(**overrides: Any) -> AnimalSuppliesUpdateVO:
    """Build an AnimalSuppliesUpdateValueObject."""
    defaults = dict(
        type_id=uuid4(),
        name=_faker.unique.word(),
        amount=round(float(_faker.pydecimal(min_value=50, max_value=500, right_digits=2)), 2),
        critical_amount=round(float(_faker.pydecimal(min_value=5, max_value=25, right_digits=2)), 2),
        unit_of_measurement=UnitOfMeasurement.KILOGRAMS,
    )
    defaults.update(overrides)
    return AnimalSuppliesUpdateVO(**defaults)


def make_animal_supply_list_params(**overrides: Any) -> AnimalSuppliesListParamsVO:
    """Build AnimalSuppliesListQueryParamsValueObject."""
    defaults: dict[str, Any] = {}
    defaults.update(overrides)
    return AnimalSuppliesListParamsVO(**defaults)


# ── Supply Types ─────────────────────────────────────────────────────────


def make_supply_type_create(**overrides: Any) -> SupplyTypeCreateVO:
    """Build an AnimalSupplyTypeCreateValueObject."""
    defaults = dict(name=_faker.unique.word())
    defaults.update(overrides)
    return SupplyTypeCreateVO(**defaults)


def make_supply_type_entity(**overrides: Any) -> SupplyTypeEntity:
    """Build a SupplyTypeEntity."""
    defaults = dict(id=uuid4(), name=_faker.unique.word())
    defaults.update(overrides)
    return SupplyTypeEntity(**defaults)


def make_supply_type_list_params(**overrides: Any) -> SupplyTypeListParamsVO:
    """Build AnimalSupplyTypeListQueryParamsValueObject."""
    defaults: dict[str, Any] = {}
    defaults.update(overrides)
    return SupplyTypeListParamsVO(**defaults)


def make_supply_type_update(**overrides: Any) -> SupplyTypeUpdateVO:
    """Build an AnimalSupplyTypeUpdateValueObject."""
    defaults = dict(name=_faker.unique.word())
    defaults.update(overrides)
    return SupplyTypeUpdateVO(**defaults)
