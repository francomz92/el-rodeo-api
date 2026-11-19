"""Unit tests for Market Pydantic input schema constraints.

Validates that Pydantic create schemas reject invalid input at the
API boundary, as required by the input-validation spec.
"""

from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError


class TestSaleCreateSchema:
    """SaleCreateSchema must reject negative numeric values."""

    def test_rejects_negative_price(self) -> None:
        from src.market.infrastructure.adapters.http.input.sale_schemas import (
            SaleCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            SaleCreateSchema(
                animal_id=uuid4(),
                buyer_id=uuid4(),
                sale_date=date.today(),
                price=-100.0,
                price_per_kg=10.0,
                weight=100.0,
            )
        errors = exc.value.errors()
        assert any("price" in e["loc"] for e in errors)

    def test_rejects_negative_price_per_kg(self) -> None:
        from src.market.infrastructure.adapters.http.input.sale_schemas import (
            SaleCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            SaleCreateSchema(
                animal_id=uuid4(),
                buyer_id=uuid4(),
                sale_date=date.today(),
                price=100.0,
                price_per_kg=-10.0,
                weight=100.0,
            )
        errors = exc.value.errors()
        assert any("price_per_kg" in e["loc"] for e in errors)

    def test_rejects_negative_weight(self) -> None:
        from src.market.infrastructure.adapters.http.input.sale_schemas import (
            SaleCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            SaleCreateSchema(
                animal_id=uuid4(),
                buyer_id=uuid4(),
                sale_date=date.today(),
                price=100.0,
                price_per_kg=10.0,
                weight=-100.0,
            )
        errors = exc.value.errors()
        assert any("weight" in e["loc"] for e in errors)


class TestBuyerCreateSchema:
    """BuyerCreateSchema must reject empty/oversized string fields."""

    def test_rejects_empty_name(self) -> None:
        from src.market.infrastructure.adapters.http.input.buyer_schemas import (
            BuyerCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            BuyerCreateSchema(
                name="",
                description="Test buyer",
                contact_number="123456789",
                contact_address="Test address",
            )
        errors = exc.value.errors()
        assert any("name" in e["loc"] for e in errors)

    def test_rejects_name_longer_than_100(self) -> None:
        from src.market.infrastructure.adapters.http.input.buyer_schemas import (
            BuyerCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            BuyerCreateSchema(
                name="A" * 101,
                description="Test buyer",
                contact_number="123456789",
                contact_address="Test address",
            )
        errors = exc.value.errors()
        assert any("name" in e["loc"] for e in errors)

    def test_accepts_valid_buyer(self) -> None:
        from src.market.infrastructure.adapters.http.input.buyer_schemas import (
            BuyerCreateSchema,
        )

        schema = BuyerCreateSchema(
            name="Valid Buyer",
            description="Test buyer",
            contact_number="123456789",
            contact_address="Test address",
        )
        assert schema.name == "Valid Buyer"
