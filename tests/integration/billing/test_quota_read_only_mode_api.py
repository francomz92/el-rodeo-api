"""HTTP contract of the read-only mode above the plan limit (T6/T9, S2/S9).

The gated aggregates are ``animals`` and ``users`` (the two resources with a
counter, S1). Their write endpoints are classified by S9:

===================  =========================  ====================  ==================
aggregate            ``grow``                   ``shrink``            ``neutral``
===================  =========================  ====================  ==================
animals              create                     sale, deletion        editing animal data
users                invite, role assignment    deactivation          editing user data
===================  =========================  ====================  ==================

Read-only mode starts *above* the limit: ``grow`` and ``neutral`` writes are
rejected there, every ``shrink`` write and every read stays available (S2 —
without that exception a tenant above the limit could not regularise itself).

Coverage of T9: at-the-limit, above-the-limit, no subscription, unlimited
(``-1``) and concurrency. The concurrency case is the mutex bound: a stalled
lock holder must not keep a write waiting forever (the bound added in T9).

Requires a reachable PostgreSQL test database.
"""

import asyncio
import os
import time
from datetime import date
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import delete, event, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from src.auth.infrastructure.persistence.models._user_models import User
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.infrastructure.persistence.models._plans import Plan as PlanModel
from src.billing.infrastructure.persistence.models._subscriptions import (
    Subscription as SubscriptionModel,
)
from src.billing.infrastructure.presentation.dependencies.quota_dependencies import (
    PostgresQuotaUsageLock,
    advisory_lock_key,
)
from src.cattle.domain.constants.animal import AnimalStatus
from src.cattle.infrastructure.persistence.models._animal_models import (
    Animal,
    AnimalProtocols,
)
from tests.integration.billing.entitlements_seed import (
    seed_tenant_entitlements,
    set_plan_quotas,
)

pytestmark = [pytest.mark.asyncio]

ANIMALS_PATH = "/cattle/animals"
INVITE_PATH = "/auth/invite"
PROFILE_PATH = "/auth/users/me"
SALES_PATH = "/market/sales"

PLAN_AGNOSTIC_MESSAGE = "Esta funcionalidad requiere un plan superior"


def _animal_payload(type_id: str) -> dict[str, object]:
    """A minimal valid ``AnimalCreationSchema`` body."""
    return {
        "type_id": type_id,
        "caravana": f"CAR-{uuid4().hex[:6]}",
        "breed": "Angus",
        "tag": f"TAG-{uuid4().hex[:6]}",
        "date_of_birth": "2023-01-15",
        "initial_weight": 150.0,
        "initial_weight_date": "2023-01-15",
    }


def _invite_payload() -> dict[str, object]:
    """A minimal valid ``InviteSchema`` body (role ≤ the inviter's ADMIN)."""
    return {
        "name": "Invited User",
        "dni": uuid4().hex[:8],
        "email": f"invited-{uuid4().hex[:8]}@example.com",
        "role": "editor",
    }


async def _counted_animals(session: AsyncSession, tenant_id: UUID) -> int:
    """Usage of the ``animals`` resource, counted on its owning table (S5)."""
    statement = select(func.count(Animal.id)).where(
        Animal.tenant_id == tenant_id,
        Animal.status != AnimalStatus.SOLD,
    )
    return int((await session.execute(statement)).scalar() or 0)


async def _active_users(session: AsyncSession, tenant_id: UUID) -> int:
    """Usage of the ``users`` resource, counted on its owning table (S5)."""
    statement = select(func.count(User.id)).where(
        User.tenant_id == tenant_id,
        User.is_active.is_(True),
    )
    return int((await session.execute(statement)).scalar() or 0)


async def _set_limit(
    session: AsyncSession,
    plan_type: PlanTypeEntity,
    resource: str,
    limit: int,
) -> None:
    """Put one quota of ``plan_type`` at ``limit`` (other quotas are cleared)."""
    await set_plan_quotas(session, plan_type, [{"name": resource, "limit": limit, "description": "test limit"}])


async def _drop_subscription(session: AsyncSession, tenant_id: UUID) -> None:
    await session.execute(delete(SubscriptionModel).where(SubscriptionModel.tenant_id == tenant_id))
    await session.commit()


async def _insert_animal(
    session: AsyncSession,
    tenant_id: UUID,
    user_id: str,
    type_id: str,
) -> UUID:
    """Insert one extra READY animal of the tenant, raising its counted usage."""
    animal_id = uuid4()
    session.add(
        Animal(
            id=animal_id,
            user_id=UUID(user_id),
            tenant_id=tenant_id,
            type_id=UUID(type_id),
            caravana=f"CAR-RO-{uuid4().hex[:6]}",
            tag=f"TAG-RO-{uuid4().hex[:6]}",
            date_of_birth=date(2023, 1, 15),
            initial_weight=150.0,
            initial_weight_date=date(2023, 1, 15),
            last_weight=320.0,
            breed="Angus",
            status=AnimalStatus.READY,
        )
    )
    await session.commit()
    return animal_id


async def _make_sellable(session: AsyncSession, tenant_id: UUID, animal_id: str) -> None:
    """Give an existing animal the protocol a sale requires."""
    session.add(
        AnimalProtocols(
            tenant_id=tenant_id,
            animal_id=UUID(animal_id),
            vaccinated=True,
            vaccinated_date=date(2024, 1, 1),
            sale_permission=True,
            sale_permission_date=date(2024, 1, 1),
        )
    )
    await session.commit()


@pytest_asyncio.fixture(autouse=True, loop_scope="function")
async def _restore_plan_quotas(seed_session):
    """Clear the quota lists this module writes onto the shared plan rows.

    Plan rows are session-wide, so a test that states a limit must not leak it
    into the rest of the run. The catalog the suite seeds by default carries no
    quotas at all (``upsert_plan``), so ``[]`` is the pre-test state.

    ``loop_scope="function"`` is not decoration: async fixtures default to the
    session loop (``asyncio_default_fixture_loop_scope`` in ``pyproject.toml``)
    while every test body runs in its own loop, and a ``NullPool`` session only
    opens its asyncpg connection on the first statement, which here happens in
    the test body. Running this restore in the session loop therefore reached a
    connection owned by a different, already closed loop; the write raised
    ``attached to a different loop``, the session kept its transaction open, and
    the final ``seed_session.close()`` could not roll it back either, so the
    connection was never checked in ("The garbage collector is trying to clean
    up non-checked-in connection"). Restoring in the test's own loop commits in
    the loop that owns the connection, which checks it in before the fixture
    that owns the session is torn down.
    """
    yield
    await seed_session.execute(update(PlanModel).values(quotas=[]))
    await seed_session.commit()


class TestAnimalsReadOnlyMode:
    """S2/S9: the animals aggregate above and at its limit."""

    async def test_at_the_limit_a_create_is_rejected_and_an_edit_is_allowed(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
        test_animal_id: str,
        test_animal_type_id: str,
    ) -> None:
        """Read-only mode starts above the limit: at it, edits still pass."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)
        usage = await _counted_animals(seed_session, test_tenant_id)
        await _set_limit(seed_session, PlanTypeEntity.PRO, "animals", usage)

        edit = await client.put(
            f"{ANIMALS_PATH}/{test_animal_id}",
            json={"type_id": test_animal_type_id, "breed": "Hereford"},
        )
        create = await client.post(ANIMALS_PATH, json=_animal_payload(test_animal_type_id))
        deletion = await client.delete(f"{ANIMALS_PATH}/{test_animal_id}")

        assert edit.status_code == 200, edit.text
        assert create.status_code == 409, create.text
        assert create.json()["error"]["code"] == "quota_exceeded_error"
        assert deletion.status_code == 204, deletion.text

    async def test_above_the_limit_edits_are_rejected_and_deletions_and_reads_pass(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
        test_user_id: str,
        test_animal_id: str,
        test_animal_type_id: str,
    ) -> None:
        """S2: above the limit only reductions and reads survive."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)
        await _insert_animal(seed_session, test_tenant_id, test_user_id, test_animal_type_id)
        usage = await _counted_animals(seed_session, test_tenant_id)
        assert usage >= 2
        await _set_limit(seed_session, PlanTypeEntity.PRO, "animals", usage - 1)

        edit = await client.put(
            f"{ANIMALS_PATH}/{test_animal_id}",
            json={"type_id": test_animal_type_id, "breed": "Hereford"},
        )
        listing = await client.get(ANIMALS_PATH)
        detail = await client.get(f"{ANIMALS_PATH}/{test_animal_id}")
        deletion = await client.delete(f"{ANIMALS_PATH}/{test_animal_id}")

        assert edit.status_code == 409, edit.text
        assert edit.json()["error"]["code"] == "quota_exceeded_error"
        assert listing.status_code == 200, listing.text
        assert detail.status_code == 200, detail.text
        assert deletion.status_code == 204, deletion.text

    async def test_without_a_subscription_a_write_that_needs_the_limit_fails_closed(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
        test_animal_id: str,
        test_animal_type_id: str,
    ) -> None:
        """S5: no plan is a 403, never a silent write.

        The cattle routes are gated by ``cattle.write`` before the quota, so a
        plan-less tenant is closed here for two reasons at once. The
        quota-only fail-closed path (and its S2 exception for reductions) is
        pinned on the users aggregate, whose routes have no feature gate.
        """
        await _drop_subscription(seed_session, test_tenant_id)

        edit = await client.put(
            f"{ANIMALS_PATH}/{test_animal_id}",
            json={"type_id": test_animal_type_id, "breed": "Hereford"},
        )

        assert edit.status_code == 403, edit.text
        assert edit.json()["error"]["code"] == "plan_required_error"
        assert edit.json()["error"]["message"] == PLAN_AGNOSTIC_MESSAGE

    async def test_an_unlimited_quota_allows_every_write(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
        test_animal_id: str,
        test_animal_type_id: str,
    ) -> None:
        """S7: ``-1`` never rejects, not even the edit of a full aggregate."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.ENTERPRISE)
        await _set_limit(seed_session, PlanTypeEntity.ENTERPRISE, "animals", -1)

        create = await client.post(ANIMALS_PATH, json=_animal_payload(test_animal_type_id))
        edit = await client.put(
            f"{ANIMALS_PATH}/{test_animal_id}",
            json={"type_id": test_animal_type_id, "breed": "Hereford"},
        )
        deletion = await client.delete(f"{ANIMALS_PATH}/{test_animal_id}")

        assert create.status_code == 201, create.text
        assert edit.status_code == 200, edit.text
        assert deletion.status_code == 204, deletion.text

    async def test_a_sale_above_the_limit_is_allowed_and_frees_a_slot(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
        test_user_id: str,
        test_animal_id: str,
        test_animal_type_id: str,
        test_buyer_id: str,
    ) -> None:
        """S2/S9: selling is the animals ``shrink`` operation, so read-only mode allows it."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)
        await _make_sellable(seed_session, test_tenant_id, test_animal_id)
        await _insert_animal(seed_session, test_tenant_id, test_user_id, test_animal_type_id)
        usage = await _counted_animals(seed_session, test_tenant_id)
        assert usage >= 2
        await _set_limit(seed_session, PlanTypeEntity.PRO, "animals", usage - 1)

        sale = await client.post(
            SALES_PATH,
            json={
                "animal_id": test_animal_id,
                "buyer_id": test_buyer_id,
                "sale_date": "2024-06-15",
                "price": 1500.00,
                "price_per_kg": 12.50,
                "weight": 120.0,
                "description": "Venta en modo solo-lectura",
            },
        )

        assert sale.status_code == 201, sale.text
        seed_session.expire_all()
        assert await _counted_animals(seed_session, test_tenant_id) == usage - 1

    async def test_an_edit_and_a_deletion_keep_working_with_room_in_the_plan(
        self,
        client: AsyncClient,
        test_animal_id: str,
        test_animal_type_id: str,
    ) -> None:
        """PRESERVE: the default plan has room, so both writes behave as before."""
        edit = await client.put(
            f"{ANIMALS_PATH}/{test_animal_id}",
            json={"type_id": test_animal_type_id, "breed": "Hereford"},
        )
        deletion = await client.delete(f"{ANIMALS_PATH}/{test_animal_id}")

        assert edit.status_code == 200, edit.text
        assert deletion.status_code == 204, deletion.text


class TestUsersReadOnlyMode:
    """S2/S9: the users aggregate above and at its limit."""

    async def test_at_the_limit_an_invite_is_rejected_and_edits_and_deactivation_pass(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
        test_tenant_a_user_id: str,
    ) -> None:
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)
        usage = await _active_users(seed_session, test_tenant_id)
        await _set_limit(seed_session, PlanTypeEntity.PRO, "users", usage)

        profile = await client.put(PROFILE_PATH, json={"name": "Renamed User"})
        invite = await client.post(INVITE_PATH, json=_invite_payload())
        deactivation = await client.delete(f"/auth/users/{test_tenant_a_user_id}")

        assert profile.status_code == 200, profile.text
        assert invite.status_code == 409, invite.text
        assert invite.json()["error"]["code"] == "quota_exceeded_error"
        assert deactivation.status_code == 200, deactivation.text

    async def test_above_the_limit_role_assignment_and_profile_edits_are_rejected(
        self,
        super_admin_client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
        test_tenant_a_user_id: str,
    ) -> None:
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)
        usage = await _active_users(seed_session, test_tenant_id)
        assert usage >= 2
        await _set_limit(seed_session, PlanTypeEntity.PRO, "users", usage - 1)

        role = await super_admin_client.put(f"/auth/users/{test_tenant_a_user_id}/role", json={"role": "editor"})
        profile = await super_admin_client.put(PROFILE_PATH, json={"name": "Renamed User"})
        deactivation = await super_admin_client.delete(f"/auth/users/{test_tenant_a_user_id}")

        assert role.status_code == 409, role.text
        assert role.json()["error"]["code"] == "quota_exceeded_error"
        assert profile.status_code == 409, profile.text
        assert deactivation.status_code == 200, deactivation.text

    async def test_without_a_subscription_a_profile_edit_fails_closed(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
        test_tenant_a_user_id: str,
    ) -> None:
        await _drop_subscription(seed_session, test_tenant_id)

        profile = await client.put(PROFILE_PATH, json={"name": "Renamed User"})
        deactivation = await client.delete(f"/auth/users/{test_tenant_a_user_id}")

        assert profile.status_code == 403, profile.text
        assert profile.json()["error"]["code"] == "plan_required_error"
        assert deactivation.status_code == 200, deactivation.text

    async def test_an_unlimited_users_quota_allows_the_invite(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
    ) -> None:
        """S7: ``-1`` never rejects."""
        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.ENTERPRISE)
        await _set_limit(seed_session, PlanTypeEntity.ENTERPRISE, "users", -1)

        invite = await client.post(INVITE_PATH, json=_invite_payload())

        assert invite.status_code == 201, invite.text

    async def test_the_user_writes_keep_working_with_room_in_the_plan(
        self,
        super_admin_client: AsyncClient,
        test_tenant_a_user_id: str,
    ) -> None:
        """PRESERVE: profile edit, role assignment and deactivation as before."""
        profile = await super_admin_client.put(PROFILE_PATH, json={"name": "Renamed User"})
        role = await super_admin_client.put(f"/auth/users/{test_tenant_a_user_id}/role", json={"role": "editor"})
        deactivation = await super_admin_client.delete(f"/auth/users/{test_tenant_a_user_id}")

        assert profile.status_code == 200, profile.text
        assert role.status_code == 200, role.text
        assert deactivation.status_code == 200, deactivation.text


class TestQuotaMutexBound:
    """T9/S6: a stalled mutex holder cannot hold the write path open forever."""

    @pytest_asyncio.fixture
    async def held_animals_lock(self, test_tenant_id: UUID):
        """Hold the ``(tenant, animals)`` advisory lock from another connection."""
        engine = create_async_engine(os.environ["DB_URL"], poolclass=NullPool)
        connection = await engine.connect()
        transaction = await connection.begin()
        await connection.execute(
            text("SELECT pg_advisory_xact_lock(CAST(:lock_key AS bigint))"),
            {"lock_key": advisory_lock_key(test_tenant_id, "animals")},
        )
        try:
            yield
        finally:
            await transaction.rollback()
            await connection.close()
            await engine.dispose()

    async def test_a_held_mutex_aborts_the_write_instead_of_waiting_forever(
        self,
        client: AsyncClient,
        seed_session,
        test_tenant_id: UUID,
        test_animal_type_id: str,
        held_animals_lock: Any,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The bound is the transaction-local ``lock_timeout``, and it fails closed.

        The same request also pins its connection accounting: ``55P03`` aborts
        the transaction from the inside, so the session the ``GetSession``
        dependency opened has to be closed by that same dependency. If it is
        not, every aborted quota check leaks one pooled connection and the pool
        drains under load. The pool is read through its own checkout/checkin
        events, the public accounting of that resource, not through session
        internals.
        """
        from src.common.infrastructure.persistence.connections import db as app_db

        engine = app_db.engine
        checked_out: set[int] = set()

        def _on_checkout(dbapi_connection: Any, *_args: Any) -> None:
            checked_out.add(id(dbapi_connection))

        def _on_checkin(dbapi_connection: Any, *_args: Any) -> None:
            checked_out.discard(id(dbapi_connection))

        await seed_tenant_entitlements(seed_session, test_tenant_id, PlanTypeEntity.PRO)
        usage = await _counted_animals(seed_session, test_tenant_id)
        await _set_limit(seed_session, PlanTypeEntity.PRO, "animals", usage + 5)
        monkeypatch.setattr(PostgresQuotaUsageLock, "LOCK_TIMEOUT_MS", 250)

        event.listen(engine.sync_engine, "checkout", _on_checkout)
        event.listen(engine.sync_engine, "checkin", _on_checkin)
        try:
            started = time.monotonic()
            with pytest.raises(DBAPIError) as failure:
                await asyncio.wait_for(
                    client.post(ANIMALS_PATH, json=_animal_payload(test_animal_type_id)),
                    timeout=10,
                )
            elapsed = time.monotonic() - started

            # Fail closed: PostgreSQL aborts the waiter (55P03) instead of letting
            # the write through, and it aborts at the bound, not at the outer timeout.
            assert getattr(failure.value.orig, "sqlstate", None) == "55P03"
            assert elapsed < 5, f"the write waited {elapsed:.1f}s for a bounded mutex"
            assert not checked_out, "the aborted write left a connection checked out of the pool"
        finally:
            event.remove(engine.sync_engine, "checkout", _on_checkout)
            event.remove(engine.sync_engine, "checkin", _on_checkin)

        seed_session.expire_all()
        assert await _counted_animals(seed_session, test_tenant_id) == usage
