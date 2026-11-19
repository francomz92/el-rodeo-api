"""Unit tests for Finance Pydantic input schema constraints.

Validates that Pydantic create schemas reject invalid input at the
API boundary, as required by the input-validation spec.
"""

from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError


class TestPurchaseCreateSchema:
    """PurchaseCreateSchema must reject negative numeric values."""

    def test_rejects_negative_amount(self) -> None:
        from src.finance.infrastructure.adapters.http.input.purchase_schemas import (
            PurchaseCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            PurchaseCreateSchema(
                supply_id=uuid4(),
                amount=-50.0,
                price=100.0,
                purchase_date=date.today(),
                unit_price=10.0,
                unit_of_measurement="kg",
            )
        errors = exc.value.errors()
        assert any("amount" in e["loc"] for e in errors)

    def test_rejects_negative_price(self) -> None:
        from src.finance.infrastructure.adapters.http.input.purchase_schemas import (
            PurchaseCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            PurchaseCreateSchema(
                supply_id=uuid4(),
                amount=50.0,
                price=-100.0,
                purchase_date=date.today(),
                unit_price=10.0,
                unit_of_measurement="kg",
            )
        errors = exc.value.errors()
        assert any("price" in e["loc"] for e in errors)

    def test_rejects_negative_unit_price(self) -> None:
        from src.finance.infrastructure.adapters.http.input.purchase_schemas import (
            PurchaseCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            PurchaseCreateSchema(
                supply_id=uuid4(),
                amount=50.0,
                price=100.0,
                purchase_date=date.today(),
                unit_price=-10.0,
                unit_of_measurement="kg",
            )
        errors = exc.value.errors()
        assert any("unit_price" in e["loc"] for e in errors)

    def test_rejects_zero_amount(self) -> None:
        """Zero amount raises validation error (gt=0)."""
        from src.finance.infrastructure.adapters.http.input.purchase_schemas import (
            PurchaseCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            PurchaseCreateSchema(
                supply_id=uuid4(),
                amount=0,
                price=100.0,
                purchase_date=date.today(),
                unit_price=10.0,
                unit_of_measurement="kg",
            )
        errors = exc.value.errors()
        assert any("amount" in e["loc"] for e in errors)

    def test_rejects_zero_price(self) -> None:
        """Zero price raises validation error (gt=0)."""
        from src.finance.infrastructure.adapters.http.input.purchase_schemas import (
            PurchaseCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            PurchaseCreateSchema(
                supply_id=uuid4(),
                amount=50.0,
                price=0,
                purchase_date=date.today(),
                unit_price=10.0,
                unit_of_measurement="kg",
            )
        errors = exc.value.errors()
        assert any("price" in e["loc"] for e in errors)

    def test_rejects_zero_unit_price(self) -> None:
        """Zero unit_price raises validation error (gt=0)."""
        from src.finance.infrastructure.adapters.http.input.purchase_schemas import (
            PurchaseCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            PurchaseCreateSchema(
                supply_id=uuid4(),
                amount=50.0,
                price=100.0,
                purchase_date=date.today(),
                unit_price=0,
                unit_of_measurement="kg",
            )
        errors = exc.value.errors()
        assert any("unit_price" in e["loc"] for e in errors)

    def test_accepts_valid_purchase(self) -> None:
        """Valid purchase data passes validation."""
        from src.finance.infrastructure.adapters.http.input.purchase_schemas import (
            PurchaseCreateSchema,
        )

        schema = PurchaseCreateSchema(
            supply_id=uuid4(),
            amount=50.0,
            price=2500.0,
            purchase_date=date.today(),
            unit_price=50.0,
            unit_of_measurement="kg",
        )
        assert schema.amount == 50.0
        assert schema.price == 2500.0
        assert schema.unit_price == 50.0


class TestAnimalSuppliesCreateSchema:
    """AnimalSuppliesCreateSchema must reject empty names and negative amounts."""

    def test_rejects_empty_name(self) -> None:
        from src.finance.infrastructure.adapters.http.input.animal_supplies_schemas import (
            AnimalSuppliesCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            AnimalSuppliesCreateSchema(
                type_id=uuid4(),
                name="",
                amount=10.0,
                critical_amount=5.0,
                unit_of_measurement="kg",
            )
        errors = exc.value.errors()
        assert any("name" in e["loc"] for e in errors)

    def test_rejects_negative_amount(self) -> None:
        from src.finance.infrastructure.adapters.http.input.animal_supplies_schemas import (
            AnimalSuppliesCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            AnimalSuppliesCreateSchema(
                type_id=uuid4(),
                name="Test Supply",
                amount=-10.0,
                critical_amount=5.0,
                unit_of_measurement="kg",
            )
        errors = exc.value.errors()
        assert any("amount" in e["loc"] for e in errors)

    def test_rejects_negative_critical_amount(self) -> None:
        from src.finance.infrastructure.adapters.http.input.animal_supplies_schemas import (
            AnimalSuppliesCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            AnimalSuppliesCreateSchema(
                type_id=uuid4(),
                name="Test Supply",
                amount=10.0,
                critical_amount=-5.0,
                unit_of_measurement="kg",
            )
        errors = exc.value.errors()
        assert any("critical_amount" in e["loc"] for e in errors)

    def test_rejects_zero_amount(self) -> None:
        """Zero amount raises validation error (gt=0)."""
        from src.finance.infrastructure.adapters.http.input.animal_supplies_schemas import (
            AnimalSuppliesCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            AnimalSuppliesCreateSchema(
                type_id=uuid4(),
                name="Test Supply",
                amount=0,
                critical_amount=5.0,
                unit_of_measurement="kg",
            )
        errors = exc.value.errors()
        assert any("amount" in e["loc"] for e in errors)

    def test_rejects_zero_critical_amount(self) -> None:
        """Zero critical_amount raises validation error (gt=0)."""
        from src.finance.infrastructure.adapters.http.input.animal_supplies_schemas import (
            AnimalSuppliesCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            AnimalSuppliesCreateSchema(
                type_id=uuid4(),
                name="Test Supply",
                amount=10.0,
                critical_amount=0,
                unit_of_measurement="kg",
            )
        errors = exc.value.errors()
        assert any("critical_amount" in e["loc"] for e in errors)

    def test_rejects_description_exceeds_max_length(self) -> None:
        """Description over 500 chars raises validation error."""
        from src.finance.infrastructure.adapters.http.input.animal_supplies_schemas import (
            AnimalSuppliesCreateSchema,
        )

        with pytest.raises(ValidationError) as exc:
            AnimalSuppliesCreateSchema(
                type_id=uuid4(),
                name="Test Supply",
                amount=10.0,
                critical_amount=5.0,
                unit_of_measurement="kg",
                description="X" * 501,
            )
        errors = exc.value.errors()
        assert any("description" in e["loc"] for e in errors)

    def test_accepts_valid_supply(self) -> None:
        """Valid supply data with minimal name passes validation."""
        from src.finance.infrastructure.adapters.http.input.animal_supplies_schemas import (
            AnimalSuppliesCreateSchema,
        )

        schema = AnimalSuppliesCreateSchema(
            type_id=uuid4(),
            name="X",
            amount=10.0,
            critical_amount=5.0,
            unit_of_measurement="kg",
        )
        assert schema.name == "X"
        assert schema.amount == 10.0
        assert schema.critical_amount == 5.0
