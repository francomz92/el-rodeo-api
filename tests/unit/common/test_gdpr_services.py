"""Tests for GDPR Export use case.

Covers Phase 3 task 3.1 (GDPRExportUserDataCase).

Rewritten against the current layout: the export case reads the user from
``IUserRepository`` and pulls per-context data through the context-owned GDPR
ports (market, cattle, finance, calendar, audit). The former self-service
delete use case (GDPRDeleteUserDataCase, task 3.2) no longer exists — the
``DELETE /users/me/data`` route was retired and data unlinking now happens
through the admin-guarded auth ``SoftDeleteUserCase``, so its tests were
removed.
"""

import json
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from tests.factories import make_user_entity
from tests.mocks import MockUoW

from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.calendar.domain.repositories.gdpr_data_repository_port import (
    ICalendarGDPRDataRepository,
)
from src.cattle.domain.repositories.gdpr_data_repository_port import (
    ICattleGDPRDataRepository,
)
from src.common.application.ports.audit_log_query_port import IAuditLogQueryRepository
from src.common.application.uses_cases.gdpr_cases.export_user_data_case import (
    GDPRExportUserDataCase,
)
from src.finance.domain.repositories.gdpr_data_repository_port import (
    IFinanceGDPRDataRepository,
)
from src.market.domain.repositories.gdpr_data_repository_port import (
    IMarketGDPRDataRepository,
)

# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def user_id() -> UUID:
    return uuid4()


@pytest.fixture
def uow() -> MockUoW:
    return MockUoW()


@pytest.fixture
def user(user_id: UUID):
    """A real user entity (with a password hash) for the export profile."""
    return make_user_entity(id=user_id)


@pytest.fixture
def user_repo(uow: MockUoW):
    return uow.get_repository(IUserRepository)


@pytest.fixture
def export_repos(uow: MockUoW) -> SimpleNamespace:
    """Context-owned GDPR repositories with empty export sections."""
    market = uow.get_repository(IMarketGDPRDataRepository)
    market.fetch_buyers.return_value = []
    market.fetch_sales.return_value = []
    cattle = uow.get_repository(ICattleGDPRDataRepository)
    cattle.fetch_animals.return_value = []
    cattle.fetch_animal_protocols.return_value = []
    finance = uow.get_repository(IFinanceGDPRDataRepository)
    finance.fetch_purchases.return_value = []
    finance.fetch_animal_supplies.return_value = []
    calendar = uow.get_repository(ICalendarGDPRDataRepository)
    calendar.fetch_schedule_events.return_value = []
    audit = uow.get_repository(IAuditLogQueryRepository)
    audit.fetch_audit_log.return_value = []
    return SimpleNamespace(
        market=market,
        cattle=cattle,
        finance=finance,
        calendar=calendar,
        audit=audit,
    )


@pytest.fixture
def export_case(uow: MockUoW) -> GDPRExportUserDataCase:
    return GDPRExportUserDataCase(uow)


# ═══════════════════════════════════════════════════════════════════════════════
# 3.1 GDPR Export Use Case Tests
# ═══════════════════════════════════════════════════════════════════════════════


class TestGDPRExportUseCase:
    """Task 3.1: GDPRExportUserDataCase should collect user data across contexts."""

    async def test_export_returns_all_expected_sections(
        self,
        user_id: UUID,
        user,
        user_repo,
        export_repos: SimpleNamespace,
        export_case: GDPRExportUserDataCase,
    ):
        """export() returns the profile plus one row per context section."""
        user_repo.get_by_id.return_value = user
        export_repos.market.fetch_buyers.return_value = [{"id": uuid4()}]
        export_repos.market.fetch_sales.return_value = [{"id": uuid4()}]
        export_repos.cattle.fetch_animals.return_value = [{"id": uuid4()}]
        export_repos.cattle.fetch_animal_protocols.return_value = [{"id": uuid4()}]
        export_repos.finance.fetch_purchases.return_value = [{"id": uuid4()}]
        export_repos.finance.fetch_animal_supplies.return_value = [{"id": uuid4()}]
        export_repos.calendar.fetch_schedule_events.return_value = [{"id": uuid4()}]
        export_repos.audit.fetch_audit_log.return_value = [{"id": uuid4()}]

        result = await export_case.execute(user_id)

        assert result is not None
        profile = result["user_profile"]
        assert profile["id"] == user.id
        assert profile["name"] == user.name
        assert profile["dni"] == user.dni
        assert profile["email"] == user.email
        assert profile["role"] == "viewer"
        assert profile["created_at"] == user.created_at
        assert len(result["buyers"]) == 1
        assert len(result["sales"]) == 1
        assert len(result["animals"]) == 1
        assert len(result["animal_protocols"]) == 1
        assert len(result["purchases"]) == 1
        assert len(result["animal_supplies"]) == 1
        assert len(result["schedule_events"]) == 1
        assert len(result["audit_log"]) == 1
        # Every context reads the requested user and nothing is written.
        export_repos.market.fetch_buyers.assert_awaited_once_with(user_id)
        export_repos.audit.fetch_audit_log.assert_awaited_once_with(user_id)
        user_repo.get_by_id.assert_awaited_once_with(user_id)
        # The export is read-only: it must never commit the Unit of Work.
        export_case.uow.commit.assert_not_called()

    async def test_export_does_not_include_password_hash(
        self,
        user_id: UUID,
        user,
        user_repo,
        export_repos: SimpleNamespace,
        export_case: GDPRExportUserDataCase,
    ):
        """The password hash MUST NOT be present in the export."""
        user_repo.get_by_id.return_value = user

        result = await export_case.execute(user_id)

        assert result is not None
        assert "password" not in result["user_profile"]
        assert "_hashed_password" not in result["user_profile"]
        assert user.hashed_password not in json.dumps(result, default=str)

    async def test_export_with_no_associated_data(
        self,
        user_id: UUID,
        user,
        user_repo,
        export_repos: SimpleNamespace,
        export_case: GDPRExportUserDataCase,
    ):
        """When user has no associated data, sections should be empty lists."""
        user_repo.get_by_id.return_value = user

        result = await export_case.execute(user_id)

        assert result is not None
        assert result["user_profile"]["id"] == user.id
        assert result["buyers"] == []
        assert result["sales"] == []
        assert result["animals"] == []
        assert result["animal_protocols"] == []
        assert result["purchases"] == []
        assert result["animal_supplies"] == []
        assert result["schedule_events"] == []
        assert result["audit_log"] == []

    async def test_export_with_none_user_returns_none(
        self,
        user_id: UUID,
        user_repo,
        export_repos: SimpleNamespace,
        export_case: GDPRExportUserDataCase,
    ):
        """When user is not found, export() returns None without reading contexts."""
        user_repo.get_by_id.return_value = None

        result = await export_case.execute(user_id)

        assert result is None
        export_repos.market.fetch_buyers.assert_not_called()
        export_repos.audit.fetch_audit_log.assert_not_called()
