"""Unit tests for animal protocol use cases.

Rewritten against the current animal protocol layout: the use cases live in
``src.cattle.application.uses_cases.animal_protocol_cases`` (singular module
names) and their domain services in
``src.cattle.domain.services.animal_protocol_services``.
"""

from datetime import date, timedelta
from uuid import UUID

import pytest
from tests.factories import (
    make_animal_entity,
    make_animal_protocol_entity,
    make_animal_protocol_list_params,
    make_animal_protocol_update,
)
from tests.mocks import MockUoW

from src.cattle.application.uses_cases.animal_protocol_cases.delete_animal_protocol_case import (
    DeleteAnimalProtocolCase,
)
from src.cattle.application.uses_cases.animal_protocol_cases.get_animal_protocol_case import (
    GetAnimalProtocolCase,
)
from src.cattle.application.uses_cases.animal_protocol_cases.list_animal_protocol_case import (
    ListAnimalProtocolCase,
)
from src.cattle.application.uses_cases.animal_protocol_cases.update_animal_protocol_case import (
    UpdateAnimalProtocolCase,
)
from src.cattle.domain.constants.animal import AnimalStatus
from src.cattle.domain.repositories.animals_repository_port import IAnimalsRepository
from src.cattle.domain.repositories.protocol_animals_repository_port import (
    IAnimalProtocolsRepository,
)
from src.cattle.domain.services.animal_protocol_services.delete_animal_protocol_service import (
    DeleteAnimalProtocolService,
)
from src.cattle.domain.services.animal_protocol_services.get_animal_protocol_service import (
    GetAnimalProtocolService,
)
from src.cattle.domain.services.animal_protocol_services.list_animal_protocol_service import (
    ListAnimalProtocolService,
)
from src.cattle.domain.services.animal_protocol_services.update_animal_protocol_service import (
    UpdateAnimalProtocolService,
)
from src.common.domain.exceptions import NotFoundError


class TestGetAnimalProtocolCase:
    """GetAnimalProtocolCase retrieves the protocol of a given animal."""

    def setup_method(self) -> None:
        self.service = GetAnimalProtocolService()
        self.uow = MockUoW()
        self.case = GetAnimalProtocolCase(uow=self.uow, service=self.service)

    async def test_execute_returns_protocol_for_animal(self) -> None:
        animal_id = UUID("00000000-0000-0000-0000-00000000000a")
        expected = make_animal_protocol_entity(animal=make_animal_entity(id=animal_id))
        repo = self.uow.get_repository(IAnimalProtocolsRepository)
        repo.get_by_animal_id.return_value = expected

        result = await self.case.execute(animal_id)

        assert result == expected
        assert result.animal.id == animal_id
        repo.get_by_animal_id.assert_awaited_once_with(animal_id)

    async def test_execute_raises_when_no_protocol_for_animal(self) -> None:
        unknown_id = UUID("00000000-0000-0000-0000-0000000000bb")
        repo = self.uow.get_repository(IAnimalProtocolsRepository)
        repo.get_by_animal_id.return_value = None

        with pytest.raises(NotFoundError):
            await self.case.execute(unknown_id)

        repo.get_by_animal_id.assert_awaited_once_with(unknown_id)


class TestListAnimalProtocolCase:
    """ListAnimalProtocolCase lists protocols."""

    def setup_method(self) -> None:
        self.service = ListAnimalProtocolService()
        self.uow = MockUoW()
        self.case = ListAnimalProtocolCase(uow=self.uow, service=self.service)

    async def test_execute_returns_protocol_list(self) -> None:
        expected = [make_animal_protocol_entity(), make_animal_protocol_entity()]
        filters = make_animal_protocol_list_params()
        repo = self.uow.get_repository(IAnimalProtocolsRepository)
        repo.list_for_user.return_value = expected

        result = await self.case.execute(filters, limit=10, offset=0, order_by="id")

        assert result == expected
        repo.list_for_user.assert_awaited_once_with(filters, limit=10, offset=0, order_by="id")


class TestUpdateAnimalProtocolCase:
    """UpdateAnimalProtocolCase updates a protocol and syncs the animal status."""

    def setup_method(self) -> None:
        self.service = UpdateAnimalProtocolService()
        self.uow = MockUoW()
        self.case = UpdateAnimalProtocolCase(uow=self.uow, service=self.service)

    async def test_execute_updates_successfully(self) -> None:
        animal_id = UUID("00000000-0000-0000-0000-00000000000a")
        protocol_id = UUID("00000000-0000-0000-0000-000000000001")
        data = make_animal_protocol_update(vaccinated=False, sale_permission=False)
        existing = make_animal_protocol_entity(id=protocol_id)
        expected = make_animal_protocol_entity(id=protocol_id)
        repo = self.uow.get_repository(IAnimalProtocolsRepository)
        repo.get_by_id.return_value = existing
        repo.get_by_animal_id.return_value = existing
        repo.update_data.return_value = expected
        animal_repo = self.uow.get_repository(IAnimalsRepository)

        result = await self.case.execute(animal_id=animal_id, id=protocol_id, data=data)

        assert result == expected
        repo.update_data.assert_awaited_once_with(protocol_id, data)
        # Protocol without vaccination/sale permission -> animal is NOT ready to sell.
        animal_repo.update_status.assert_awaited_once_with(animal_id, AnimalStatus.NOT_READY)
        self.uow.commit.assert_awaited_once()

    async def test_execute_marks_animal_ready_when_protocol_allows_sale(self) -> None:
        animal_id = UUID("00000000-0000-0000-0000-00000000000a")
        protocol_id = UUID("00000000-0000-0000-0000-000000000001")
        yesterday = date.today() - timedelta(days=1)
        data = make_animal_protocol_update(vaccinated=False, sale_permission=False)
        sellable = make_animal_protocol_entity(
            id=protocol_id,
            animal=make_animal_entity(status=AnimalStatus.READY),
            vaccinated=True,
            vaccinated_date=yesterday,
            sale_permission=True,
            sale_permission_date=yesterday,
        )
        repo = self.uow.get_repository(IAnimalProtocolsRepository)
        repo.get_by_id.return_value = sellable
        repo.get_by_animal_id.return_value = sellable
        repo.update_data.return_value = sellable
        animal_repo = self.uow.get_repository(IAnimalsRepository)

        result = await self.case.execute(animal_id=animal_id, id=protocol_id, data=data)

        assert result == sellable
        # Vaccinated + sale permission on a non-sold animal -> animal is ready to sell.
        animal_repo.update_status.assert_awaited_once_with(animal_id, AnimalStatus.READY)
        self.uow.commit.assert_awaited_once()


class TestDeleteAnimalProtocolCase:
    """DeleteAnimalProtocolCase deletes a protocol."""

    def setup_method(self) -> None:
        self.service = DeleteAnimalProtocolService()
        self.uow = MockUoW()
        self.case = DeleteAnimalProtocolCase(uow=self.uow, service=self.service)

    async def test_execute_deletes_protocol(self) -> None:
        protocol_id = UUID("00000000-0000-0000-0000-000000000001")
        repo = self.uow.get_repository(IAnimalProtocolsRepository)
        repo.get_by_id.return_value = make_animal_protocol_entity(id=protocol_id)

        await self.case.execute(protocol_id)

        repo.delete.assert_awaited_once_with(protocol_id)
        self.uow.commit.assert_awaited_once()

    async def test_execute_raises_when_not_found(self) -> None:
        protocol_id = UUID("00000000-0000-0000-0000-000000000001")
        repo = self.uow.get_repository(IAnimalProtocolsRepository)
        repo.get_by_id.return_value = None

        with pytest.raises(NotFoundError):
            await self.case.execute(protocol_id)

        repo.delete.assert_not_called()
        self.uow.commit.assert_not_called()
