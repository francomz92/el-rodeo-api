"""Unit tests for CreateTenantCase.

Verifies tenant creation with OWNER role, slug uniqueness, inline trial
provisioning, and no trial on failure.
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from tests.factories import make_user_entity
from tests.mocks import MockUoW

from src.auth.application.ports.trial_provisioner import ITrialProvisioner
from src.auth.domain.repositories.tenant_repository_port import ITenantRepository
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.auth.domain.services.tenant_services.register_user_service import RegisterUserService
from src.common.domain.exceptions import DuplicatedError


class TestCreateTenantCase:
    """CreateTenantCase creates tenant + OWNER user and provisions trial."""

    def setup_method(self) -> None:
        self.service = RegisterUserService(security_service=MagicMock())
        self.uow = MockUoW()
        self.security = MagicMock()
        self.security.hash_password = AsyncMock(return_value="hashed_value")
        self.service.security_service = self.security
        self.event_bus = MagicMock()
        self.event_bus.dispatch = AsyncMock()
        self.token_service = MagicMock()
        self.trial_provisioner = MagicMock(spec=ITrialProvisioner)
        self.trial_provisioner.provision_trial = AsyncMock()
        from src.auth.application.uses_cases.tenant_cases.create_tenant_case import (
            CreateTenantCase,
        )

        self.case = CreateTenantCase(
            uow=self.uow,
            security_service=self.security,
            register_service=self.service,
            event_bus=self.event_bus,
            token_service=self.token_service,
            trial_provisioner=self.trial_provisioner,
        )

    async def _setup_success_scenario(
        self,
        user_dni: str = "12345678",
        user_email: str = "owner@campo.com",
    ) -> tuple[uuid4, MagicMock, MagicMock]:
        """Configure repos for a successful execute() call and return key fixtures."""
        from datetime import datetime, timezone

        from src.auth.domain.entities._tenant_entity import TenantEntity

        user_repo = self.uow.get_repository(IUserRepository)
        user_repo.exists.return_value = False
        user_repo.create.return_value = make_user_entity()

        tenant_repo = self.uow.get_repository(ITenantRepository)
        tenant_repo.get_by_slug.return_value = None
        fake_tenant_id = uuid4()
        tenant_repo.create.return_value = TenantEntity(
            plan_id=None,
            id=fake_tenant_id,
            name="Mi Campo",
            slug="mi-campo",
            created_at=datetime.now(tz=timezone.utc),
            updated_at=datetime.now(tz=timezone.utc),
        )

        self.token_service.generate = MagicMock(return_value="test-token")
        return fake_tenant_id, user_repo, tenant_repo

    async def test_execute_creates_tenant_and_owner_user(self) -> None:
        """SUPER_ADMIN creates tenant -> tenant + OWNER user created."""
        fake_tenant_id, user_repo, tenant_repo = await self._setup_success_scenario()

        result = await self.case.execute(
            tenant_name="Mi Campo",
            slug="mi-campo",
            name="Owner User",
            dni="12345678",
            email="owner@campo.com",
            redirect_url="http://example.com/confirm",
        )

        assert result is not None
        # Verify tenant was created with the right name and slug
        tenant_repo.create.assert_awaited_once_with(name="Mi Campo", slug="mi-campo")
        # Verify the user had tenant_id and OWNER role
        created_call_kwargs = user_repo.create.call_args
        created_data = created_call_kwargs[1]["data"]
        assert created_data.tenant_id == fake_tenant_id
        assert created_data.role.name == "OWNER"
        # Token generated with tenant context
        self.token_service.generate.assert_called_once()
        self.event_bus.dispatch.assert_awaited_once()
        dispatched = self.event_bus.dispatch.call_args[0][0]
        assert "password" not in str(dispatched.metadata)
        # Single atomic commit: tenant + user + trial
        assert self.uow.commit.await_count == 1

    async def test_provisions_trial_on_success(self) -> None:
        """After success, the trial provisioner runs with the tenant ID."""
        fake_tenant_id, _, _ = await self._setup_success_scenario()

        await self.case.execute(
            tenant_name="Mi Campo",
            slug="mi-campo",
            name="Owner User",
            dni="11223344",
            email="trial@campo.com",
            redirect_url="http://example.com/confirm",
        )

        self.trial_provisioner.provision_trial.assert_awaited_once()
        assert self.trial_provisioner.provision_trial.await_args[0][0] == fake_tenant_id

    async def test_execute_raises_on_duplicate_slug(self) -> None:
        """Duplicate slug returns 409 (DuplicatedError)."""
        from datetime import datetime, timezone

        from src.auth.domain.entities._tenant_entity import TenantEntity

        user_repo = self.uow.get_repository(IUserRepository)
        user_repo.exists.return_value = False
        user_repo.create.return_value = make_user_entity()

        tenant_repo = self.uow.get_repository(ITenantRepository)
        existing_tenant = TenantEntity(
            plan_id=None,
            id=uuid4(),
            name="Existing",
            slug="mi-campo",
            created_at=datetime.now(tz=timezone.utc),
            updated_at=datetime.now(tz=timezone.utc),
        )
        tenant_repo.get_by_slug.return_value = existing_tenant

        with pytest.raises(DuplicatedError):
            await self.case.execute(
                tenant_name="Mi Campo",
                slug="mi-campo",
                name="Owner User",
                dni="87654321",
                email="dup@campo.com",
                redirect_url="http://example.com/confirm",
            )

        tenant_repo.create.assert_not_called()
        self.uow.commit.assert_not_called()
        self.trial_provisioner.provision_trial.assert_not_called()

    async def test_no_trial_on_duplicate_user(self) -> None:
        """When user already exists, trial is NOT provisioned."""
        user_repo = self.uow.get_repository(IUserRepository)
        user_repo.exists.return_value = True  # simulate duplicate

        with pytest.raises(DuplicatedError):
            await self.case.execute(
                tenant_name="Mi Campo",
                slug="mi-campo",
                name="Owner User",
                dni="00000000",
                email="fail@campo.com",
                redirect_url="http://example.com/confirm",
            )

        self.trial_provisioner.provision_trial.assert_not_called()
