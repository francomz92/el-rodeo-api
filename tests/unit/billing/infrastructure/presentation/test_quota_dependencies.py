"""Wiring tests for the quota dependency provider (S5/S7).

The provider must build counters on the UoW's already-open session — never a
new database session or a second unit of work — and hand the case a resolver
keyed by resource name.

``require_quota`` (odd/tasks/quota-enforcement.md T4/S8) is the enforcement
entry point: it shares the request's unit of work instead of owning one, so it
never enters or disposes it, and the mutex it relies on is a PostgreSQL
advisory *transaction* lock (S6), released by the database on commit.
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi import params

from src.auth.infrastructure.adapters.user_usage_counter import UserUsageCounter
from src.billing.application.uses_cases.quota_cases.check_quota_case import (
    CheckQuotaCase,
)
from src.billing.domain.exceptions import PlanRequiredError
from src.billing.domain.services.quota_policy import QuotaOperation
from src.billing.infrastructure.presentation.dependencies import quota_dependencies
from src.billing.infrastructure.presentation.dependencies.quota_dependencies import (
    PostgresQuotaUsageLock,
    _build_usage_counter_resolver,
    _get_check_quota_case,
    advisory_lock_key,
    require_quota,
)
from src.cattle.infrastructure.adapters.animal_usage_counter import AnimalUsageCounter


class _RecordingCase:
    """Case double that records the (tenant, resource, operation) it was asked for."""

    def __init__(self) -> None:
        self.calls: list[tuple[UUID, str, QuotaOperation]] = []

    async def execute(
        self,
        tenant_id: UUID,
        resource: str,
        delta: int = 1,
        skip_check: bool = False,
        operation: QuotaOperation = QuotaOperation.GROW,
    ) -> None:
        self.calls.append((tenant_id, resource, operation))


class _RecordingUoW:
    """UoW double that records whether anyone entered, exited or disposed it."""

    def __init__(self) -> None:
        self.db = MagicMock()
        self.entered = 0
        self.exited = 0
        self.disposed = 0

    async def __aenter__(self):
        self.entered += 1
        return self

    async def __aexit__(self, *args):
        self.exited += 1

    async def dispose(self) -> None:
        self.disposed += 1


class TestQuotaDependencies:
    def test_resolver_binds_counters_to_the_shared_uow_session(self) -> None:
        uow = MagicMock()

        resolve = _build_usage_counter_resolver(uow)

        animals = resolve("animals")
        users = resolve("users")
        assert isinstance(animals, AnimalUsageCounter)
        assert isinstance(users, UserUsageCounter)
        assert animals.db is uow.db
        assert users.db is uow.db

    def test_resolver_returns_none_for_unknown_resources(self) -> None:
        resolve = _build_usage_counter_resolver(MagicMock())

        assert resolve("vet_visits") is None

    def test_case_receives_the_shared_uow_and_resolver(self) -> None:
        uow = MagicMock()

        case = _get_check_quota_case(uow)

        assert isinstance(case, CheckQuotaCase)
        assert case.uow is uow
        assert isinstance(case._resolve_usage_counter("animals"), AnimalUsageCounter)

    def test_case_binds_the_mutex_to_the_shared_uow_session(self) -> None:
        """S6: the lock is taken on the request's transaction, not a new one."""
        uow = MagicMock()

        case = _get_check_quota_case(uow)

        assert isinstance(case._usage_lock, PostgresQuotaUsageLock)
        assert case._usage_lock.db is uow.db


class TestAdvisoryLockKey:
    """S6: the mutex axis is (tenant, resource)."""

    def test_key_is_stable_for_the_same_tenant_and_resource(self) -> None:
        tenant_id = uuid4()

        assert advisory_lock_key(tenant_id, "animals") == advisory_lock_key(tenant_id, "animals")

    def test_key_differs_per_resource_and_per_tenant(self) -> None:
        tenant_id = uuid4()
        other_tenant_id = uuid4()

        assert advisory_lock_key(tenant_id, "animals") != advisory_lock_key(tenant_id, "users")
        assert advisory_lock_key(tenant_id, "animals") != advisory_lock_key(other_tenant_id, "animals")

    def test_key_fits_the_signed_64_bit_lock_argument(self) -> None:
        key = advisory_lock_key(uuid4(), "animals")

        assert -(2**63) <= key < 2**63


class TestPostgresQuotaUsageLock:
    @pytest.mark.asyncio
    async def test_takes_a_transaction_scoped_lock_on_the_shared_session(self) -> None:
        session = AsyncMock()
        lock = PostgresQuotaUsageLock(session)
        tenant_id = uuid4()

        await lock.acquire(tenant_id, "animals")

        statement, parameters = session.execute.await_args.args
        assert "pg_advisory_xact_lock" in str(statement)
        assert parameters == {"lock_key": advisory_lock_key(tenant_id, "animals")}

    def test_uses_the_transaction_lock_not_the_session_lock(self) -> None:
        """Only the transaction variant is released on commit (S6)."""
        assert "pg_advisory_xact_lock" in PostgresQuotaUsageLock.LOCK_STATEMENT
        assert "pg_advisory_lock" not in PostgresQuotaUsageLock.LOCK_STATEMENT


class TestQuotaLockTimeout:
    """A stalled mutex holder must not hold the waiter until its own timeout.

    ``pg_advisory_xact_lock`` waits without a bound by default, so a request
    that stalls while holding the lock would keep every other request of the
    same ``(tenant, resource)`` waiting until the HTTP client gave up. The
    bound is a transaction-local ``lock_timeout`` set before the lock is
    taken: PostgreSQL aborts the wait (``55P03``) and the request fails
    closed instead of hanging.
    """

    def test_the_bound_is_finite_and_documented(self) -> None:
        assert PostgresQuotaUsageLock.LOCK_TIMEOUT_MS == 5_000

    @pytest.mark.asyncio
    async def test_sets_a_transaction_local_timeout_before_taking_the_lock(self) -> None:
        session = AsyncMock()
        lock = PostgresQuotaUsageLock(session)

        await lock.acquire(uuid4(), "animals")

        calls = session.execute.await_args_list
        assert len(calls) == 2
        timeout_statement, timeout_parameters = calls[0].args
        assert "set_config" in str(timeout_statement)
        assert "lock_timeout" in str(timeout_statement)
        # ``true`` is SET LOCAL: the bound dies with the request transaction.
        assert str(timeout_statement).rstrip().endswith("true)")
        assert timeout_parameters == {"lock_timeout": "5000ms"}
        assert "pg_advisory_xact_lock" in str(calls[1].args[0])


class TestRequireQuotaGuard:
    """T4/S8: the gate shares the request UoW and runs after role/feature."""

    def test_guard_exposes_the_resource_it_enforces(self) -> None:
        guard = require_quota("animals")

        assert isinstance(guard, params.Depends)
        assert guard.dependency.resource == "animals"  # type: ignore[attr-defined]

    def test_guard_defaults_to_the_growth_operation(self) -> None:
        """PRESERVE: T5 wiring named no operation and keeps counting as growth."""
        guard = require_quota("animals")

        assert guard.dependency.operation is QuotaOperation.GROW  # type: ignore[attr-defined]

    def test_guard_exposes_the_operation_it_enforces(self) -> None:
        """S9: the classification is readable from the mounted dependency."""
        guard = require_quota("animals", QuotaOperation.NEUTRAL)

        assert guard.dependency.resource == "animals"  # type: ignore[attr-defined]
        assert guard.dependency.operation is QuotaOperation.NEUTRAL  # type: ignore[attr-defined]

    @pytest.mark.asyncio
    async def test_guard_checks_the_declared_resource_for_the_current_tenant(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        case = _RecordingCase()
        monkeypatch.setattr(quota_dependencies, "_get_check_quota_case", lambda uow: case)
        tenant_id = uuid4()
        uow = _RecordingUoW()

        await require_quota("animals").dependency(  # type: ignore[attr-defined]
            MagicMock(tenant_id=tenant_id),
            uow,
        )

        assert case.calls == [(tenant_id, "animals", QuotaOperation.GROW)]
        assert uow.entered == 0
        assert uow.exited == 0
        assert uow.disposed == 0

    @pytest.mark.asyncio
    async def test_guard_forwards_the_operation_to_the_case(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        case = _RecordingCase()
        monkeypatch.setattr(quota_dependencies, "_get_check_quota_case", lambda uow: case)
        tenant_id = uuid4()

        await require_quota("animals", QuotaOperation.NEUTRAL).dependency(  # type: ignore[attr-defined]
            MagicMock(tenant_id=tenant_id),
            _RecordingUoW(),
        )

        assert case.calls == [(tenant_id, "animals", QuotaOperation.NEUTRAL)]

    @pytest.mark.asyncio
    async def test_a_shrink_guard_never_blocks_a_write(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """S2: a reduction is always allowed, so the guard never even checks."""
        case = _RecordingCase()
        monkeypatch.setattr(quota_dependencies, "_get_check_quota_case", lambda uow: case)

        await require_quota("animals", QuotaOperation.SHRINK).dependency(  # type: ignore[attr-defined]
            MagicMock(tenant_id=None),
            _RecordingUoW(),
        )

        assert case.calls == []

    @pytest.mark.asyncio
    async def test_guard_fails_closed_when_the_tenant_is_unknown(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        case = _RecordingCase()
        monkeypatch.setattr(quota_dependencies, "_get_check_quota_case", lambda uow: case)
        uow = _RecordingUoW()

        with pytest.raises(PlanRequiredError) as exc_info:
            await require_quota("animals").dependency(  # type: ignore[attr-defined]
                MagicMock(tenant_id=None),
                uow,
            )

        assert exc_info.value.error_code == "plan_required_error"
        assert case.calls == []
        assert uow.entered == 0
        assert uow.exited == 0
