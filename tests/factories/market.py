"""Factory helpers for market domain objects (Sale, Buyer)."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import uuid4

from faker import Faker

from src.market.domain.entities.buyers import BuyerEntity
from src.market.domain.entities.sales import SaleEntity
from src.market.domain.value_objects.buyer_value_objects import (
    BuyerCreateValueObject,
    BuyerUpdateValueObject,
)
from src.market.domain.value_objects.sale_value_objects import (
    SaleCreateValueObject,
    SaleListQueryParamsValueObject,
    SaleUpdateValueObject,
)

_faker = Faker()


def _compute_price_per_kg(price: Decimal, weight: float) -> Decimal:
    """Compute a price_per_kg that is exactly consistent within tolerance."""
    return (price / Decimal(str(weight))).quantize(Decimal("0.01"))


def make_sale_create(**overrides: Any) -> SaleCreateValueObject:
    """Build a SaleCreateValueObject with realistic defaults."""
    price = _faker.pydecimal(min_value=100, max_value=5000, right_digits=2)
    weight = round(float(_faker.pydecimal(min_value=50, max_value=500, right_digits=2)), 2)
    defaults = dict(
        user_id=uuid4(),
        animal_id=uuid4(),
        buyer_id=uuid4(),
        sale_date=_faker.date_between(start_date="-1y"),
        price=price,
        price_per_kg=_compute_price_per_kg(price, weight),
        weight=weight,
        description=_faker.sentence(nb_words=8),
    )
    defaults.update(overrides)
    return SaleCreateValueObject(**defaults)


def make_sale_entity(**overrides: Any) -> SaleEntity:
    """Build a SaleEntity with realistic defaults."""
    price = _faker.pydecimal(min_value=100, max_value=5000, right_digits=2)
    weight = round(float(_faker.pydecimal(min_value=50, max_value=500, right_digits=2)), 2)
    defaults = dict(
        id=uuid4(),
        tenant_id=uuid4(),
        sale_date=_faker.date_between(start_date="-1y"),
        price=price,
        price_per_kg=_compute_price_per_kg(price, weight),
        weight=weight,
        description=_faker.sentence(nb_words=8),
        buyer_id=uuid4(),
        animal_id=uuid4(),
        created_at=datetime.now(tz=timezone.utc),
    )
    defaults.update(overrides)
    return SaleEntity(**defaults)


def make_sale_list_params(**overrides: Any) -> SaleListQueryParamsValueObject:
    """Build a SaleListQueryParamsValueObject with no filters by default."""
    defaults: dict[str, Any] = {}
    defaults.update(overrides)
    return SaleListQueryParamsValueObject(**defaults)


def make_sale_update(**overrides: Any) -> SaleUpdateValueObject:
    """Build a SaleUpdateValueObject with no fields set by default."""
    defaults: dict[str, Any] = {}
    defaults.update(overrides)
    return SaleUpdateValueObject(**defaults)


def make_buyer_create(**overrides: Any) -> BuyerCreateValueObject:
    """Build a BuyerCreateValueObject with realistic defaults."""
    defaults = dict(
        user_id=uuid4(),
        name=_faker.company(),
        description=_faker.catch_phrase(),
        contact_number=_faker.phone_number()[:10],
        contact_address=_faker.address(),
    )
    defaults.update(overrides)
    return BuyerCreateValueObject(**defaults)


def make_buyer_update(**overrides: Any) -> BuyerUpdateValueObject:
    """Build a BuyerUpdateValueObject with no fields set by default."""
    defaults: dict[str, Any] = {}
    defaults.update(overrides)
    return BuyerUpdateValueObject(**defaults)


def make_buyer_entity(**overrides: Any) -> BuyerEntity:
    """Build a BuyerEntity with realistic defaults."""
    defaults = dict(
        id=uuid4(),
        tenant_id=uuid4(),
        created_at=datetime.now(tz=timezone.utc),
        name=_faker.company(),
        description=_faker.catch_phrase(),
        contact_number=_faker.phone_number(),
        contact_address=_faker.address(),
    )
    defaults.update(overrides)
    return BuyerEntity(**defaults)
