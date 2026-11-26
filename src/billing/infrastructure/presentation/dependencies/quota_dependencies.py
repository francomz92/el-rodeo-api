"""Dependency injection wiring for billing quota enforcement.

Builds ``CheckQuotaCase`` with the request's shared unit of work and a
resolver of per-resource usage counters (odd/tasks/pro-feature-gate.md S5/S7).
Each counter is bound to the request session already held by the UoW, so the
case never opens (and disposes) a second unit of work.

``require_quota`` is the enforcement entry point of
``odd/tasks/quota-enforcement.md`` (T4/S8): it shares the request's UoW instead
of owning one, and the mutex that serializes counting with the caller's insert
(S6) is a PostgreSQL advisory *transaction* lock taken on that same session,
so the database releases it when the request transaction commits or rolls
back.
"""

import hashlib
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.infrastructure.adapters.user_usage_counter import UserUsageCounter
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    GetCurrentUser,
)
from src.billing.application.ports.resource_usage_counter import (
    IResourceUsageCounter,
    ResourceUsageCounterResolver,
)
from src.billing.application.uses_cases.quota_cases.check_quota_case import (
    CheckQuotaCase,
)
from src.billing.application.uses_cases.quota_cases.quota_usage_lock import (
    IQuotaUsageLock,
)
from src.billing.domain.exceptions import PlanRequiredError
from src.cattle.infrastructure.adapters.animal_usage_counter import AnimalUsageCounter
from src.common.infrastructure.presentation.dependencies.uow import GetUnitOfWork


class PostgresQuotaUsageLock:
    """Advisory transaction lock keyed by ``(tenant, resource)`` (S6).

    ``pg_advisory_xact_lock`` is held by the current transaction and released
    by PostgreSQL on commit or rollback, so the caller gets no release step
    and a failing request can never leak the mutex. The session is the one
    already open for the request: the lock, the counter query and the insert
    all run on the same transaction.
    """

    LOCK_STATEMENT = "SELECT pg_advisory_xact_lock(CAST(:lock_key AS bigint))"

    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def acquire(self, tenant_id: UUID, resource: str) -> None:
        await self.db.execute(
            text(self.LOCK_STATEMENT),
            {"lock_key": advisory_lock_key(tenant_id, resource)},
        )


def advisory_lock_key(tenant_id: UUID, resource: str) -> int:
    """Derive the signed 64-bit advisory-lock key of a ``(tenant, resource)`` pair.

    The key must be identical across processes and restarts, so it is a
    stable digest of the pair rather than ``hash()``.
    """
    digest = hashlib.sha256(f"quota:{tenant_id}:{resource}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _build_usage_counter_resolver(uow: GetUnitOfWork) -> ResourceUsageCounterResolver:
    """Bind one counter per resource to the request's shared session."""
    counters: list[IResourceUsageCounter] = [
        AnimalUsageCounter(uow.db),
        UserUsageCounter(uow.db),
    ]
    by_resource = {counter.resource: counter for counter in counters}
    return by_resource.get


def _build_usage_lock(uow: GetUnitOfWork) -> IQuotaUsageLock:
    """Bind the quota mutex to the request's shared transaction (S6)."""
    return PostgresQuotaUsageLock(uow.db)


def _get_check_quota_case(uow: GetUnitOfWork) -> CheckQuotaCase:
    return CheckQuotaCase(
        uow=uow,
        usage_counter_resolver=_build_usage_counter_resolver(uow),
        usage_lock=_build_usage_lock(uow),
    )


GetCheckQuotaCase = Annotated[CheckQuotaCase, Depends(_get_check_quota_case)]


def require_quota(resource: str):
    """Create a FastAPI Depends guard that enforces the plan quota of ``resource``.

    Usage (after ``require_role`` and ``require_feature``, per S8):

        @router.post(
            "/animals",
            dependencies=[
                require_role(UserRole.EDITOR),
                require_feature("cattle.write"),
                require_quota("animals"),
            ],
        )
        async def register_animal(...): ...

    The guard shares the request's unit of work (S8): it never enters
    ``async with uow`` and never disposes it, because the endpoint's use case
    commits that same transaction — which is also what releases the mutex
    taken around the count (S6).

    Raises PlanRequiredError (HTTP 403, ``plan_required_error``) when the
    tenant is unknown or has no resolvable plan (S5), and
    QuotaExceededException (HTTP 409, ``quota_exceeded_error``) when the
    request does not fit the plan quota (S3).
    """

    async def _quota_checker(current_user: GetCurrentUser, uow: GetUnitOfWork) -> None:
        tenant_id = current_user.tenant_id
        if tenant_id is None:
            raise PlanRequiredError(resource)
        await _get_check_quota_case(uow).execute(
            tenant_id=tenant_id,
            resource=resource,
        )

    # Introspection hook only: lets tests and tooling read back which resource a
    # mounted dependency enforces. FastAPI ignores extra callable attributes, so
    # the request path is unchanged.
    _quota_checker.resource = resource  # type: ignore[attr-defined]

    return Depends(_quota_checker)


__all__ = ["GetCheckQuotaCase", "PostgresQuotaUsageLock", "advisory_lock_key", "require_quota"]
