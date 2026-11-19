"""Unit tests for the fail-closed tenant scoping of TenantAwareRepository."""

from uuid import uuid4

import pytest
from sqlalchemy import select

from src.cattle.infrastructure.persistence.models import Animal
from src.common.domain.exceptions import NotPermissionError
from src.common.infrastructure.persistence.repositories.tenant_aware_repository import (
    TenantAwareRepository,
)


class FakeTenantAwareRepository(TenantAwareRepository):
    _model = Animal

    def __init__(self, tenant_id: object = None, bypass_filter: bool = False) -> None:
        self.db = None  # type: ignore[assignment]
        self._tenant_id = tenant_id  # type: ignore[assignment]
        self._bypass = bypass_filter


class TestTenantFailClosed:
    def _repo(self, tenant_id: object, bypass_filter: bool = False) -> FakeTenantAwareRepository:
        return FakeTenantAwareRepository(tenant_id, bypass_filter=bypass_filter)

    def test_filter_with_tenant_adds_where_clause(self) -> None:
        repo = self._repo(uuid4())
        stmt = repo._filter_tenant(select(Animal))
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "tenant_id" in compiled

    def test_filter_without_tenant_raises(self) -> None:
        repo = self._repo(None)
        with pytest.raises(NotPermissionError):
            repo._filter_tenant(select(Animal))

    def test_bypass_without_tenant_returns_statement_unchanged(self) -> None:
        repo = self._repo(None, bypass_filter=True)
        stmt = repo._filter_tenant(select(Animal))
        assert str(stmt) == str(select(Animal))

    def test_bypass_with_tenant_returns_statement_unchanged(self) -> None:
        repo = self._repo(uuid4(), bypass_filter=True)
        stmt = repo._filter_tenant(select(Animal))
        assert str(stmt) == str(select(Animal))
