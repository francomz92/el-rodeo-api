"""Factory helpers for cattle domain objects (Animal, AnimalType, AnimalProtocol)."""

from typing import Any
from uuid import uuid4

from faker import Faker

from src.cattle.domain.constants.animal import AnimalStatus
from src.cattle.domain.entities.animal_entity import AnimalEntity, AnimalTypeEntity
from src.cattle.domain.entities.animal_protocol_entity import AnimalProtocolEntity
from src.cattle.domain.value_objects.animal_protocol_value_object import (
    AnimalProtocolCreateValueObject as AnimalProtocolCreateVO,
    AnimalProtocolListQueryParamsValueObject as AnimalProtocolListParamsVO,
    AnimalProtocolUpdateValueObject as AnimalProtocolUpdateVO,
)
from src.cattle.domain.value_objects.animal_type_value_object import (
    AnimalTypeCreateValueObject as AnimalTypeCreateVO,
    AnimalTypeListQueryParamsValueObject as AnimalTypeListParamsVO,
    AnimalTypeUpdateValueObject,
)
from src.cattle.domain.value_objects.animal_value_object import (
    AnimalCreateValueObject as AnimalCreateVO,
    AnimalsListQueryParamsValueObject as AnimalsListParamsVO,
    AnimalUpdateValueObject as AnimalUpdateVO,
)

_faker = Faker()


def make_animal_create(**overrides: Any) -> AnimalCreateVO:
    """Build an AnimalCreateValueObject with realistic defaults."""
    defaults = dict(
        user_id=uuid4(),
        type_id=uuid4(),
        caravana=_faker.unique.bothify(text="CAR-??????"),
        breed=_faker.word(),
        tag=_faker.unique.bothify(text="TAG-??????"),
        date_of_birth=_faker.date_between(start_date="-3y", end_date="-1y"),
        initial_weight=round(float(_faker.pydecimal(min_value=100, max_value=300, right_digits=2)), 2),
        initial_weight_date=_faker.date_between(start_date="-3y", end_date="-1y"),
        last_weight=round(float(_faker.pydecimal(min_value=200, max_value=500, right_digits=2)), 2),
        status=AnimalStatus.NOT_READY,
    )
    defaults.update(overrides)
    return AnimalCreateVO(**defaults)


def make_animal_entity(**overrides: Any) -> AnimalEntity:
    """Build an AnimalEntity with realistic defaults."""
    defaults = dict(
        id=uuid4(),
        tenant_id=uuid4(),
        caravana=_faker.unique.bothify(text="CAR-??????"),
        tag=_faker.unique.bothify(text="TAG-??????"),
        date_of_birth=_faker.date_between(start_date="-3y", end_date="-1y"),
        initial_weight=round(float(_faker.pydecimal(min_value=100, max_value=300, right_digits=2)), 2),
        initial_weight_date=_faker.date_between(start_date="-3y", end_date="-1y"),
        last_weight=round(float(_faker.pydecimal(min_value=200, max_value=500, right_digits=2)), 2),
        breed=_faker.word(),
        status=AnimalStatus.NOT_READY,
    )
    defaults.update(overrides)
    return AnimalEntity(**defaults)


def make_animal_list_params(**overrides: Any) -> AnimalsListParamsVO:
    """Build AnimalsListQueryParamsValueObject with no filters by default."""
    defaults: dict[str, Any] = {}
    defaults.update(overrides)
    return AnimalsListParamsVO(**defaults)


def make_animal_update(**overrides: Any) -> AnimalUpdateVO:
    """Build an AnimalUpdateValueObject with minimal defaults."""
    defaults = dict(
        user_id=uuid4(),
        type_id=uuid4(),
    )
    defaults.update(overrides)
    return AnimalUpdateVO(**defaults)


# ── Animal Types ──────────────────────────────────────────────────────────


def make_animal_type_create(**overrides: Any) -> AnimalTypeCreateVO:
    """Build an AnimalTypeCreateValueObject."""
    defaults = dict(name=_faker.unique.word())
    defaults.update(overrides)
    return AnimalTypeCreateVO(**defaults)


def make_animal_type_entity(**overrides: Any) -> AnimalTypeEntity:
    """Build an AnimalTypeEntity."""
    defaults = dict(id=uuid4(), name=_faker.unique.word())
    defaults.update(overrides)
    return AnimalTypeEntity(**defaults)


def make_animal_type_list_params(**overrides: Any) -> AnimalTypeListParamsVO:
    """Build AnimalTypeListQueryParamsValueObject with no filters."""
    defaults: dict[str, Any] = {}
    defaults.update(overrides)
    return AnimalTypeListParamsVO(**defaults)


def make_animal_type_update(**overrides: Any) -> AnimalTypeUpdateValueObject:
    """Build an AnimalTypeUpdateValueObject."""
    defaults = dict(name=_faker.unique.word())
    defaults.update(overrides)
    return AnimalTypeUpdateValueObject(**defaults)


# ── Animal Protocols ─────────────────────────────────────────────────────


def make_animal_protocol_create(**overrides: Any) -> AnimalProtocolCreateVO:
    """Build an AnimalProtocolCreateValueObject."""
    defaults = dict(animal_id=uuid4())
    defaults.update(overrides)
    return AnimalProtocolCreateVO(**defaults)


def make_animal_protocol_entity(**overrides: Any) -> AnimalProtocolEntity:
    """Build an AnimalProtocolEntity with realistic defaults."""
    defaults = dict(
        id=uuid4(),
        tenant_id=uuid4(),
        animal=make_animal_entity(),
        vaccinated=False,
        vaccinated_date=None,
        sale_permission=False,
        sale_permission_date=None,
    )
    defaults.update(overrides)
    return AnimalProtocolEntity(**defaults)


def make_animal_protocol_list_params(**overrides: Any) -> AnimalProtocolListParamsVO:
    """Build AnimalProtocolListQueryParamsValueObject."""
    defaults: dict[str, Any] = {}
    defaults.update(overrides)
    return AnimalProtocolListParamsVO(**defaults)


def make_animal_protocol_update(**overrides: Any) -> AnimalProtocolUpdateVO:
    """Build an AnimalProtocolUpdateValueObject."""
    defaults = dict(user_id=uuid4(), vaccinated=False, vaccinated_date=None, sale_permission=False, sale_permission_date=None)
    defaults.update(overrides)
    return AnimalProtocolUpdateVO(**defaults)
