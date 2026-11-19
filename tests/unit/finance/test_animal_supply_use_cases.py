"""Unit tests for animal supply use cases."""

from uuid import UUID

from tests.factories import (
    make_animal_supply_create,
    make_animal_supply_entity,
    make_animal_supply_list_params,
    make_animal_supply_update,
)
from tests.mocks import MockUoW

from src.finance.application.uses_cases.animal_supply_cases.create_animal_supplies_case import (
    CreateAnimalSuppliesCase,
)
from src.finance.application.uses_cases.animal_supply_cases.delete_animal_supplies_case import (
    DeleteAnimalSuppliesCase,
)
from src.finance.application.uses_cases.animal_supply_cases.get_animal_supplies_case import (
    GetAnimalSuppliesCase,
)
from src.finance.application.uses_cases.animal_supply_cases.list_animal_supplies_case import (
    ListAnimalSuppliesCase,
)
from src.finance.application.uses_cases.animal_supply_cases.update_animal_supplies_case import (
    UpdateAnimalSuppliesCase,
)
from src.finance.domain.repositories.animal_supplies import IAnimalSuppliesRepository
from src.finance.domain.repositories.animal_supply_types import ISupplyTypesRepository
from src.finance.domain.repositories.purchases import IPurchasesRepository
from src.finance.domain.services.animal_supply_services.create_animal_supplies_service import (
    CreateAnimalSuppliesService,
)
from src.finance.domain.services.animal_supply_services.delete_animal_supplies_service import (
    DeleteAnimalSuppliesService,
)
from src.finance.domain.services.animal_supply_services.get_animal_supplies_service import (
    GetAnimalSuppliesService,
)
from src.finance.domain.services.animal_supply_services.list_animal_supplies_service import (
    ListAnimalSuppliesService,
)
from src.finance.domain.services.animal_supply_services.update_animal_supplies_service import (
    UpdateAnimalSuppliesService,
)
from src.finance.domain.services.animal_supply_type_services.get_animal_supply_type_service import (
    GetSupplyTypeService,
)


class TestCreateAnimalSuppliesCase:
    """CreateAnimalSuppliesCase creates a supply via UoW."""

    def setup_method(self) -> None:
        self.service = CreateAnimalSuppliesService()
        self.get_supply_type_service = GetSupplyTypeService()
        self.uow = MockUoW()
        self.case = CreateAnimalSuppliesCase(
            uow=self.uow,
            service=self.service,
            get_supply_type_service=self.get_supply_type_service,
        )

    async def test_execute_creates_supply_successfully(self) -> None:
        data = make_animal_supply_create(amount=100.0, critical_amount=20.0)
        expected = make_animal_supply_entity()
        repo = self.uow.get_repository(IAnimalSuppliesRepository)
        type_repo = self.uow.get_repository(ISupplyTypesRepository)
        repo.create.return_value = expected
        repo.list_for_user.return_value = ([], 0)  # no duplicate supply
        type_repo.exists.return_value = True

        result = await self.case.execute(data)

        assert result == expected
        repo.create.assert_awaited_once_with(data)
        self.uow.commit.assert_awaited_once()


class TestGetAnimalSuppliesCase:
    """GetAnimalSuppliesCase retrieves a supply."""

    def setup_method(self) -> None:
        self.service = GetAnimalSuppliesService()
        self.uow = MockUoW()
        self.case = GetAnimalSuppliesCase(uow=self.uow, service=self.service)

    async def test_execute_returns_supply(self) -> None:
        supply_id = UUID("00000000-0000-0000-0000-000000000001")
        expected = make_animal_supply_entity(id=supply_id)
        repo = self.uow.get_repository(IAnimalSuppliesRepository)
        repo.get_by_id.return_value = expected

        result = await self.case.execute(id=supply_id)

        assert result == expected


class TestListAnimalSuppliesCase:
    """ListAnimalSuppliesCase lists supplies."""

    def setup_method(self) -> None:
        self.service = ListAnimalSuppliesService()
        self.uow = MockUoW()
        self.case = ListAnimalSuppliesCase(uow=self.uow, service=self.service)

    async def test_execute_returns_list(self) -> None:
        filters = make_animal_supply_list_params()
        expected = [make_animal_supply_entity(), make_animal_supply_entity()]
        repo = self.uow.get_repository(IAnimalSuppliesRepository)
        repo.list_for_user.return_value = (expected, 2)

        result = await self.case.execute(
            filters=filters,
            limit=10,
            offset=0,
            order_by="name",
        )

        assert result == (expected, 2)


class TestUpdateAnimalSuppliesCase:
    """UpdateAnimalSuppliesCase updates a supply."""

    def setup_method(self) -> None:
        self.service = UpdateAnimalSuppliesService()
        self.get_supply_type_service = GetSupplyTypeService()
        self.uow = MockUoW()
        self.case = UpdateAnimalSuppliesCase(
            uow=self.uow,
            service=self.service,
            get_supply_type_service=self.get_supply_type_service,
        )

    async def test_execute_updates_successfully(self) -> None:
        supply_id = UUID("00000000-0000-0000-0000-000000000001")
        data = make_animal_supply_update(amount=30.0, critical_amount=10.0)
        expected = make_animal_supply_entity(id=supply_id)
        supply_for_validation = make_animal_supply_entity(id=supply_id, amount=5.0, critical_amount=10.0)
        repo = self.uow.get_repository(IAnimalSuppliesRepository)
        repo.get_by_id.return_value = supply_for_validation
        repo.update_data.return_value = expected
        type_repo = self.uow.get_repository(ISupplyTypesRepository)
        type_repo.exists.return_value = True

        result = await self.case.execute(id=supply_id, data=data)

        assert result == expected
        repo.update_data.assert_awaited_once()
        self.uow.commit.assert_awaited_once()


class TestDeleteAnimalSuppliesCase:
    """DeleteAnimalSuppliesCase deletes a supply."""

    def setup_method(self) -> None:
        self.service = DeleteAnimalSuppliesService()
        self.uow = MockUoW()
        self.case = DeleteAnimalSuppliesCase(uow=self.uow, service=self.service)

    async def test_execute_deletes_supply(self) -> None:
        supply_id = UUID("00000000-0000-0000-0000-000000000001")
        repo = self.uow.get_repository(IAnimalSuppliesRepository)
        repo.get_by_id.return_value = make_animal_supply_entity(id=supply_id, amount=0.0)
        purchase_repo = self.uow.get_repository(IPurchasesRepository)
        purchase_repo.list_for_user.return_value = ([], 0, False)  # no related purchases

        await self.case.execute(id=supply_id)

        repo.delete.assert_awaited_once_with(id=supply_id)
        self.uow.commit.assert_awaited_once()
