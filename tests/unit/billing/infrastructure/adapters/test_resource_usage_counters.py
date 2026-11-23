"""Tests for the per-resource usage counters (odd/tasks/pro-feature-gate.md S5).

Each counter must count on the table that owns the resource — never on
``subscription.metadata`` — applying the owning domain's notion of "exists".
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.infrastructure.adapters.user_usage_counter import UserUsageCounter
from src.cattle.infrastructure.adapters.animal_usage_counter import AnimalUsageCounter


def _session_returning(count: int | None) -> tuple[AsyncSession, MagicMock]:
    session = MagicMock(spec=AsyncSession)
    session.execute = AsyncMock()
    result = MagicMock()
    result.scalar.return_value = count
    session.execute.return_value = result
    return session, session.execute


def _compiled(execute_mock: MagicMock) -> str:
    statement = execute_mock.await_args.args[0]
    return str(statement)


class TestAnimalUsageCounter:
    async def test_counts_the_animal_table_for_the_tenant(self) -> None:
        tenant_id = uuid4()
        session, execute = _session_returning(7)
        counter = AnimalUsageCounter(session)

        usage = await counter.count_for_tenant(tenant_id)

        assert usage == 7
        sql = _compiled(execute)
        assert "FROM animals" in sql
        assert "animals.tenant_id" in sql
        assert tenant_id in execute.await_args.args[0].compile().params.values()

    async def test_excludes_sold_animals(self) -> None:
        """SOLD is the domain's terminal status (``AnimalEntity.can_update``)."""
        session, execute = _session_returning(0)
        counter = AnimalUsageCounter(session)

        assert counter.resource == "animals"
        await counter.count_for_tenant(uuid4())

        assert "animals.status" in _compiled(execute)

    async def test_none_count_is_zero(self) -> None:
        session, _ = _session_returning(None)
        counter = AnimalUsageCounter(session)

        assert await counter.count_for_tenant(uuid4()) == 0


class TestUserUsageCounter:
    async def test_counts_the_user_table_for_the_tenant(self) -> None:
        tenant_id = uuid4()
        session, execute = _session_returning(2)
        counter = UserUsageCounter(session)

        usage = await counter.count_for_tenant(tenant_id)

        assert usage == 2
        sql = _compiled(execute)
        assert "FROM users" in sql
        assert "users.tenant_id" in sql

    async def test_excludes_soft_deleted_users(self) -> None:
        """``SoftDeleteUserCase`` deactivates the user (``is_active = False``)."""
        session, execute = _session_returning(0)
        counter = UserUsageCounter(session)

        assert counter.resource == "users"
        await counter.count_for_tenant(uuid4())

        assert "users.is_active" in _compiled(execute)

    async def test_none_count_is_zero(self) -> None:
        session, _ = _session_returning(None)
        counter = UserUsageCounter(session)

        assert await counter.count_for_tenant(uuid4()) == 0
