"""Unit tests for InviteUserCase.

Verifies role rank enforcement, tenant isolation, duplicate validation,
and no event dispatch on invite.
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from tests.factories import make_user_entity
from tests.mocks import MockUoW

from src.auth.domain.entities._user_role import UserRole
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.auth.domain.services.tenant_services.register_user_service import RegisterUserService
from src.common.domain.exceptions import DuplicatedError, NotPermissionError


class TestInviteSchema:
    """InviteSchema validates name, dni, email, role — rejecting OWNER/SUPER_ADMIN."""

    def test_valid_schema_accepted(self) -> None:
        from src.auth.infrastructure.adapters.http.input.role_schemas import InviteSchema

        schema = InviteSchema(
            name="Ana",
            dni="87654321",
            email="ana@example.com",
            role=UserRole.EDITOR,
        )
        assert schema.name == "Ana"
        assert schema.role == UserRole.EDITOR

    def test_owner_role_rejected(self) -> None:
        from src.auth.infrastructure.adapters.http.input.role_schemas import InviteSchema

        with pytest.raises(ValidationError):
            InviteSchema(
                name="Ana",
                dni="87654321",
                email="ana@example.com",
                role=UserRole.OWNER,
            )

    def test_super_admin_role_rejected(self) -> None:
        from src.auth.infrastructure.adapters.http.input.role_schemas import InviteSchema

        with pytest.raises(ValidationError):
            InviteSchema(
                name="Ana",
                dni="87654321",
                email="ana@example.com",
                role=UserRole.SUPER_ADMIN,
            )

    def test_invalid_email_rejected(self) -> None:
        from src.auth.infrastructure.adapters.http.input.role_schemas import InviteSchema

        with pytest.raises(ValidationError):
            InviteSchema(
                name="Ana",
                dni="87654321",
                email="not-an-email",
                role=UserRole.EDITOR,
            )


class TestInviteUserCase:
    """InviteUserCase role rank enforcement, tenant isolation, no event."""

    def setup_method(self) -> None:
        self.service = RegisterUserService(security_service=MagicMock())
        self.uow = MockUoW()
        self.security = MagicMock()
        self.security.hash_password = AsyncMock(return_value="hashed_value")
        self.service.security_service = self.security
        self.event_bus = MagicMock()
        self.event_bus.dispatch = AsyncMock()
        self.token_service = MagicMock()
        self.token_service.generate = MagicMock(return_value="test-invite-token")
        from src.auth.application.uses_cases.tenant_cases.invite_user_case import InviteUserCase

        self.case = InviteUserCase(
            uow=self.uow,
            security_service=self.security,
            register_service=self.service,
            event_bus=self.event_bus,
            token_service=self.token_service,
        )

    async def _execute_invite(self, inviter, name, dni, email, role):
        """Helper to call the case with consistent args."""
        return await self.case.execute(
            inviter=inviter,
            name=name,
            dni=dni,
            email=email,
            role=role,
            redirect_url="http://example.com/confirm",
        )

    async def _setup_repo_for_create(self) -> None:
        """Configure user_repo to allow creation."""
        user_repo = self.uow.get_repository(IUserRepository)
        user_repo.get_by_dni.return_value = None
        user_repo.exists.return_value = False
        user_repo.create.return_value = make_user_entity()

    async def test_admin_invites_editor_to_same_tenant(self) -> None:
        """ADMIN can invite EDITOR — role rank ≤ inviter rank."""
        inviter = make_user_entity(role=UserRole.ADMIN, tenant_id=uuid4())
        await self._setup_repo_for_create()

        result = await self._execute_invite(
            inviter=inviter,
            name="Ana",
            dni="87654321",
            email="ana@example.com",
            role=UserRole.EDITOR,
        )

        user_repo = self.uow.get_repository(IUserRepository)
        created_call = user_repo.create.call_args
        created_data = created_call[1]["data"]
        assert created_data.tenant_id == inviter.tenant_id
        assert created_data.role == UserRole.EDITOR
        self.event_bus.dispatch.assert_awaited_once()
        dispatched = self.event_bus.dispatch.call_args[0][0]
        assert dispatched.metadata["emails"] == [result.email]
        assert "password" not in str(dispatched.metadata)
        assert result is not None

    async def test_admin_cannot_invite_owner(self) -> None:
        """ADMIN cannot invite OWNER — role rank exceeds inviter rank (403)."""
        inviter = make_user_entity(role=UserRole.ADMIN, tenant_id=uuid4())

        with pytest.raises(NotPermissionError):
            await self._execute_invite(
                inviter=inviter,
                name="Bad",
                dni="99999999",
                email="bad@example.com",
                role=UserRole.OWNER,
            )

        self.uow.commit.assert_not_called()

    async def test_owner_can_invite_admin(self) -> None:
        """OWNER can invite ADMIN — role rank ≤ inviter rank."""
        inviter = make_user_entity(role=UserRole.OWNER, tenant_id=uuid4())
        await self._setup_repo_for_create()

        result = await self._execute_invite(
            inviter=inviter,
            name="Carlos",
            dni="55555555",
            email="carlos@example.com",
            role=UserRole.ADMIN,
        )

        user_repo = self.uow.get_repository(IUserRepository)
        created_call = user_repo.create.call_args
        created_data = created_call[1]["data"]
        assert created_data.role == UserRole.ADMIN
        assert result is not None

    async def test_same_tenant_isolation(self) -> None:
        """Invited user is created in inviter's tenant."""
        tenant_id = uuid4()
        inviter = make_user_entity(role=UserRole.ADMIN, tenant_id=tenant_id)
        await self._setup_repo_for_create()

        await self._execute_invite(
            inviter=inviter,
            name="Diana",
            dni="44444444",
            email="diana@example.com",
            role=UserRole.VIEWER,
        )

        user_repo = self.uow.get_repository(IUserRepository)
        created_call = user_repo.create.call_args
        created_data = created_call[1]["data"]
        assert created_data.tenant_id == tenant_id

    async def test_duplicate_email_returns_409(self) -> None:
        """Duplicate email is rejected via validate_duplicated."""
        inviter = make_user_entity(role=UserRole.ADMIN, tenant_id=uuid4())
        user_repo = self.uow.get_repository(IUserRepository)
        user_repo.get_by_dni.return_value = None
        user_repo.exists.return_value = True  # duplicate

        with pytest.raises(DuplicatedError):
            await self._execute_invite(
                inviter=inviter,
                name="Eve",
                dni="33333333",
                email="existing@example.com",
                role=UserRole.EDITOR,
            )

        user_repo.create.assert_not_called()
        self.uow.commit.assert_not_called()

    async def test_no_event_dispatched_on_permission_error(self) -> None:
        """Permission errors dispatch no event."""
        inviter = make_user_entity(role=UserRole.ADMIN, tenant_id=uuid4())
        await self._setup_repo_for_create()

        with pytest.raises(NotPermissionError):
            await self._execute_invite(
                inviter=inviter,
                name="Frank",
                dni="22222222",
                email="frank@example.com",
                role=UserRole.OWNER,
            )

        self.event_bus.dispatch.assert_not_awaited()
