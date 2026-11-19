"""Unit tests for purchase use cases."""

from uuid import UUID

import pytest
from tests.factories import (
    make_animal_supply_entity,
    make_purchase_create,
    make_purchase_entity,
    make_purchase_list_params,
)
from tests.mocks import MockUoW

from src.auth.domain.entities._user_role import UserRole
from src.common.domain.exceptions import BusinessValidationError, NotFoundError, NotPermissionError
from src.finance.application.uses_cases.purchase_cases.confirm_purchase_case import (
    ConfirmPurchaseCase,
)
from src.finance.application.uses_cases.purchase_cases.create_purchase_case import (
    CreatePurchaseCase,
)
from src.finance.application.uses_cases.purchase_cases.delete_purchase_case import (
    DeletePurchaseCase,
)
from src.finance.application.uses_cases.purchase_cases.get_purchase_case import (
    GetPurchaseCase,
)
from src.finance.application.uses_cases.purchase_cases.list_purchase_case import (
    ListPurchaseCase,
)
from src.finance.domain.constants.animal_supplies import UnitOfMeasurement
from src.finance.domain.constants.purchases import PurchaseStatus
from src.finance.domain.repositories.animal_supplies import IAnimalSuppliesRepository
from src.finance.domain.repositories.purchases import IPurchasesRepository
from src.finance.domain.services.purchase_services.confirm_purchase_service import (
    ConfirmPurchaseService,
)
from src.finance.domain.services.purchase_services.create_purchase_service import (
    CreatePurchaseService,
)
from src.finance.domain.services.purchase_services.delete_purchase_service import (
    DeletePurchaseService,
)
from src.finance.domain.services.purchase_services.get_purchase_service import (
    GetPurchaseService,
)
from src.finance.domain.services.purchase_services.list_purchase_service import (
    ListPurchaseService,
)


class TestCreatePurchaseCase:
    """CreatePurchaseCase creates a purchase via UoW."""

    def setup_method(self) -> None:
        self.service = CreatePurchaseService()
        self.uow = MockUoW()
        self.case = CreatePurchaseCase(uow=self.uow, service=self.service)

    async def test_execute_creates_purchase_successfully(self) -> None:
        from datetime import date

        data = make_purchase_create(
            amount=10.0,
            price=1000.0,
            unit_price=100.0,
            purchase_date=date(2024, 6, 15),
        )
        expected = make_purchase_entity()
        repo = self.uow.get_repository(IPurchasesRepository)
        supply_repo = self.uow.get_repository(IAnimalSuppliesRepository)
        repo.create.return_value = expected
        supply_repo.get_by_id.return_value = make_animal_supply_entity(
            unit_of_measurement=data.unit_of_measurement
        )

        result = await self.case.execute(data=data)

        assert result == expected
        repo.create.assert_awaited_once()
        self.uow.commit.assert_awaited_once()

    async def test_execute_does_not_touch_stock(self) -> None:
        """Creating a purchase leaves stock unchanged; stock is added on confirm."""
        from datetime import date

        data = make_purchase_create(
            amount=10.0,
            price=1000.0,
            unit_price=100.0,
            purchase_date=date(2024, 6, 15),
        )
        repo = self.uow.get_repository(IPurchasesRepository)
        supply_repo = self.uow.get_repository(IAnimalSuppliesRepository)
        repo.create.return_value = make_purchase_entity()
        supply_repo.get_by_id.return_value = make_animal_supply_entity(
            unit_of_measurement=data.unit_of_measurement
        )

        await self.case.execute(data=data)

        supply_repo.increase_stock.assert_not_awaited()
        supply_repo.decrease_stock.assert_not_awaited()

    async def test_execute_raises_when_unit_mismatches_supply(self) -> None:
        from datetime import date

        data = make_purchase_create(
            amount=10.0,
            price=1000.0,
            unit_price=100.0,
            purchase_date=date(2024, 6, 15),
            unit_of_measurement=UnitOfMeasurement.LITERS,
        )
        repo = self.uow.get_repository(IPurchasesRepository)
        supply_repo = self.uow.get_repository(IAnimalSuppliesRepository)
        supply_repo.get_by_id.return_value = make_animal_supply_entity(
            unit_of_measurement=UnitOfMeasurement.KILOGRAMS
        )

        with pytest.raises(BusinessValidationError) as exc:
            await self.case.execute(data=data)

        assert any(d.get("field") == "unit_of_measurement" for d in exc.value.details)
        repo.create.assert_not_awaited()
        self.uow.commit.assert_not_awaited()


class TestGetPurchaseCase:
    """GetPurchaseCase retrieves a purchase."""

    def setup_method(self) -> None:
        self.service = GetPurchaseService()
        self.uow = MockUoW()
        self.case = GetPurchaseCase(uow=self.uow, service=self.service)

    async def test_execute_returns_purchase(self) -> None:
        purchase_id = UUID("00000000-0000-0000-0000-000000000001")
        expected = make_purchase_entity(id=purchase_id)
        repo = self.uow.get_repository(IPurchasesRepository)
        repo.get_by_id.return_value = expected

        result = await self.case.execute(id=purchase_id)

        assert result == expected
        repo.get_by_id.assert_awaited_once_with(id=purchase_id)

    async def test_execute_raises_when_not_found(self) -> None:
        repo = self.uow.get_repository(IPurchasesRepository)
        repo.get_by_id.return_value = None

        with pytest.raises(NotFoundError):
            await self.case.execute(
                id=UUID("00000000-0000-0000-0000-000000000001"),
            )


class TestListPurchaseCase:
    """ListPurchaseCase lists purchases."""

    def setup_method(self) -> None:
        self.service = ListPurchaseService()
        self.uow = MockUoW()
        self.case = ListPurchaseCase(uow=self.uow, service=self.service)

    async def test_execute_returns_list(self) -> None:
        filters = make_purchase_list_params()
        expected = [make_purchase_entity(), make_purchase_entity()]
        repo = self.uow.get_repository(IPurchasesRepository)
        repo.list_for_user.return_value = (expected, 2, False)

        result = await self.case.execute(
            filters=filters,
            limit=10,
            offset=0,
            order_by="purchase_date",
        )

        assert result.items == expected
        assert result.total == 2
        assert result.has_next is False
        repo.list_for_user.assert_awaited_once_with(
            filters=filters,
            limit=10,
            offset=0,
            order_by="purchase_date",
            cursor=None,
        )


class TestDeletePurchaseCase:
    """DeletePurchaseCase deletes a purchase with state-based rules."""

    def setup_method(self) -> None:
        self.service = DeletePurchaseService()
        self.uow = MockUoW()
        self.case = DeletePurchaseCase(uow=self.uow, service=self.service)

    async def test_execute_deletes_pending_purchase_without_stock_changes(self) -> None:
        """A pending purchase holds no stock entry: deletion must not move stock."""
        purchase_id = UUID("00000000-0000-0000-0000-000000000001")
        repo = self.uow.get_repository(IPurchasesRepository)
        supply_repo = self.uow.get_repository(IAnimalSuppliesRepository)
        repo.get_by_id.return_value = make_purchase_entity(
            id=purchase_id, status=PurchaseStatus.PENDING
        )

        await self.case.execute(id=purchase_id, user_role_rank=UserRole.EDITOR.rank)

        repo.delete.assert_awaited_once_with(id=purchase_id)
        supply_repo.decrease_stock.assert_not_awaited()
        self.uow.commit.assert_awaited_once()

    async def test_execute_deletes_confirmed_purchase_and_decreases_stock(self) -> None:
        purchase_id = UUID("00000000-0000-0000-0000-000000000001")
        purchase = make_purchase_entity(id=purchase_id, status=PurchaseStatus.CONFIRMED, amount=7.5)
        repo = self.uow.get_repository(IPurchasesRepository)
        supply_repo = self.uow.get_repository(IAnimalSuppliesRepository)
        repo.get_by_id.return_value = purchase

        await self.case.execute(id=purchase_id, user_role_rank=UserRole.ADMIN.rank)

        repo.delete.assert_awaited_once_with(id=purchase_id)
        supply_repo.decrease_stock.assert_awaited_once_with(
            id=purchase.supply_id,
            amount_to_decrease=7.5,
        )
        self.uow.commit.assert_awaited_once()

    async def test_execute_confirmed_purchase_rejected_for_editor(self) -> None:
        purchase_id = UUID("00000000-0000-0000-0000-000000000001")
        repo = self.uow.get_repository(IPurchasesRepository)
        supply_repo = self.uow.get_repository(IAnimalSuppliesRepository)
        repo.get_by_id.return_value = make_purchase_entity(
            id=purchase_id, status=PurchaseStatus.CONFIRMED
        )

        with pytest.raises(NotPermissionError):
            await self.case.execute(id=purchase_id, user_role_rank=UserRole.EDITOR.rank)

        repo.delete.assert_not_called()
        supply_repo.decrease_stock.assert_not_awaited()
        self.uow.commit.assert_not_awaited()

    async def test_execute_raises_when_not_found(self) -> None:
        repo = self.uow.get_repository(IPurchasesRepository)
        repo.get_by_id.return_value = None

        with pytest.raises(NotFoundError):
            await self.case.execute(
                id=UUID("00000000-0000-0000-0000-000000000001"),
                user_role_rank=UserRole.ADMIN.rank,
            )

        repo.delete.assert_not_called()
        self.uow.commit.assert_not_called()


class TestConfirmPurchaseCase:
    """ConfirmPurchaseCase transitions a pending purchase and adds stock once."""

    def setup_method(self) -> None:
        self.service = ConfirmPurchaseService()
        self.uow = MockUoW()
        self.case = ConfirmPurchaseCase(uow=self.uow, service=self.service)

    async def test_execute_confirms_pending_purchase_and_increases_stock(self) -> None:
        user_id = UUID("00000000-0000-0000-0000-0000000000aa")
        purchase_id = UUID("00000000-0000-0000-0000-000000000001")
        pending = make_purchase_entity(
            id=purchase_id, status=PurchaseStatus.PENDING, amount=12.5
        )
        confirmed = make_purchase_entity(
            id=purchase_id,
            status=PurchaseStatus.CONFIRMED,
            amount=12.5,
            supply_id=pending.supply_id,
        )
        repo = self.uow.get_repository(IPurchasesRepository)
        supply_repo = self.uow.get_repository(IAnimalSuppliesRepository)
        supply_repo.get_by_id.return_value = make_animal_supply_entity(
            unit_of_measurement=pending.unit_of_measurement
        )
        repo.get_by_id.side_effect = [pending, confirmed]
        repo.mark_confirmed.return_value = True

        result = await self.case.execute(id=purchase_id, user_id=user_id)

        assert result == confirmed
        repo.mark_confirmed.assert_awaited_once_with(id=purchase_id, confirmed_by=user_id)
        supply_repo.increase_stock.assert_awaited_once_with(
            id=pending.supply_id,
            amount_to_increase=12.5,
        )
        self.uow.commit.assert_awaited_once()

    async def test_execute_raises_when_already_confirmed(self) -> None:
        purchase_id = UUID("00000000-0000-0000-0000-000000000001")
        repo = self.uow.get_repository(IPurchasesRepository)
        supply_repo = self.uow.get_repository(IAnimalSuppliesRepository)
        repo.get_by_id.return_value = make_purchase_entity(
            id=purchase_id, status=PurchaseStatus.CONFIRMED
        )

        with pytest.raises(BusinessValidationError):
            await self.case.execute(
                id=purchase_id,
                user_id=UUID("00000000-0000-0000-0000-0000000000aa"),
            )

        repo.mark_confirmed.assert_not_awaited()
        supply_repo.increase_stock.assert_not_awaited()
        self.uow.commit.assert_not_awaited()

    async def test_execute_raises_when_concurrent_confirmation_wins(self) -> None:
        """If the conditional update affects no rows, stock must not be added twice."""
        user_id = UUID("00000000-0000-0000-0000-0000000000aa")
        purchase_id = UUID("00000000-0000-0000-0000-000000000001")
        repo = self.uow.get_repository(IPurchasesRepository)
        supply_repo = self.uow.get_repository(IAnimalSuppliesRepository)
        supply_repo.get_by_id.return_value = make_animal_supply_entity(
            unit_of_measurement=make_purchase_entity().unit_of_measurement
        )
        repo.get_by_id.return_value = make_purchase_entity(
            id=purchase_id, status=PurchaseStatus.PENDING
        )
        repo.mark_confirmed.return_value = False

        with pytest.raises(BusinessValidationError):
            await self.case.execute(id=purchase_id, user_id=user_id)

        supply_repo.increase_stock.assert_not_awaited()
        self.uow.commit.assert_not_awaited()

    async def test_execute_raises_when_unit_mismatches_supply(self) -> None:
        purchase_id = UUID("00000000-0000-0000-0000-000000000001")
        purchase = make_purchase_entity(
            id=purchase_id, status=PurchaseStatus.PENDING, unit_of_measurement=UnitOfMeasurement.LITERS
        )
        repo = self.uow.get_repository(IPurchasesRepository)
        supply_repo = self.uow.get_repository(IAnimalSuppliesRepository)
        supply_repo.get_by_id.return_value = make_animal_supply_entity(
            unit_of_measurement=UnitOfMeasurement.KILOGRAMS
        )
        repo.get_by_id.return_value = purchase

        with pytest.raises(BusinessValidationError):
            await self.case.execute(
                id=purchase_id,
                user_id=UUID("00000000-0000-0000-0000-0000000000aa"),
            )

        repo.mark_confirmed.assert_not_awaited()
        supply_repo.increase_stock.assert_not_awaited()

    async def test_execute_raises_when_not_found(self) -> None:
        repo = self.uow.get_repository(IPurchasesRepository)
        repo.get_by_id.return_value = None

        with pytest.raises(NotFoundError):
            await self.case.execute(
                id=UUID("00000000-0000-0000-0000-000000000001"),
                user_id=UUID("00000000-0000-0000-0000-0000000000aa"),
            )

        self.uow.commit.assert_not_called()
