"""Wiring tests for the feature-gate dependency (odd/tasks/pro-feature-gate.md S6/S7/S8).

The gate reads entitlement through the request's shared unit of work: it never
opens, exits or disposes its own UoW, and it resolves the tenant from the
already-authenticated current user.
"""

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi import params

from src.auth.domain.entities import UserEntity, UserRole
from src.billing.application.ports.tenant_entitlements import TenantEntitlements
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.plans import FeatureEntity, PlanEntity
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.exceptions import PlanRequiredError
from src.billing.infrastructure.presentation.dependencies import (
    entitlement_dependencies as deps,
)

FEATURE = "reports.export"


def _user(tenant_id: UUID | None) -> UserEntity:
    now = datetime.now(tz=timezone.utc)
    return UserEntity(
        id=uuid4(),
        name="Feature Gate User",
        dni=uuid4().hex[:8],
        email="gate@example.com",
        created_at=now,
        role=UserRole.ADMIN,
        tenant_id=tenant_id,
    )


def _plan(
    features: list[FeatureEntity],
    plan_type: PlanTypeEntity = PlanTypeEntity.FREE,
) -> PlanEntity:
    return PlanEntity(
        id=uuid4(),
        plan_type=plan_type,
        name=plan_type.name.capitalize(),
        description=f"{plan_type.value} plan",
        features=features,
        quotas=[],
    )


def _entitlements(
    features: list[FeatureEntity],
    status: SubscriptionStatus = SubscriptionStatus.ACTIVE,
    plan_type: PlanTypeEntity = PlanTypeEntity.FREE,
) -> TenantEntitlements:
    now = datetime.now(tz=timezone.utc)
    subscription = SubscriptionEntity(
        id=uuid4(),
        tenant_id=uuid4(),
        plan_id=uuid4(),
        status=status,
        current_period_start=now - timedelta(days=10),
        current_period_end=now + timedelta(days=20),
    )
    return TenantEntitlements(plan=_plan(features, plan_type), subscription=subscription, evaluated_at=now)


class _RecordingReader:
    """Reader double that records the tenant ids the gate asked about."""

    def __init__(self, entitlements: TenantEntitlements | None) -> None:
        self.entitlements = entitlements
        self.queried_tenant_ids: list[UUID] = []

    async def get_entitlements_for_tenant(
        self,
        tenant_id: UUID,
    ) -> TenantEntitlements | None:
        self.queried_tenant_ids.append(tenant_id)
        return self.entitlements


class _PlanListRepository:
    """Plan listing double: only ``list_all`` is used to name a plan."""

    def __init__(self, plans: list[PlanEntity]) -> None:
        self.plans = plans
        self.list_calls = 0

    async def list_all(self) -> list[PlanEntity]:
        self.list_calls += 1
        return list(self.plans)


def _install(
    monkeypatch: pytest.MonkeyPatch,
    reader: _RecordingReader,
    plan_repository: _PlanListRepository,
) -> None:
    monkeypatch.setattr(deps, "_get_tenant_entitlements_reader", lambda uow: reader)
    monkeypatch.setattr(deps, "_get_plan_repository", lambda uow: plan_repository)


def _assert_shared_uow_untouched(uow: MagicMock) -> None:
    """The gate must not enter/exit or dispose the request's shared UoW (S7)."""
    assert uow.__aenter__.call_count == 0  # type: ignore[attr-defined]
    assert uow.__aexit__.call_count == 0  # type: ignore[attr-defined]
    assert uow.dispose.call_count == 0
    assert uow.db.close.call_count == 0
    assert uow.db.dispose.call_count == 0


class TestRequireFeatureDependency:
    @pytest.mark.asyncio
    async def test_records_the_tenant_id_it_queried(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        tenant_id = uuid4()
        reader = _RecordingReader(_entitlements([FeatureEntity(FEATURE, enabled=True)]))
        _install(monkeypatch, reader, _PlanListRepository([]))
        uow = MagicMock()

        await deps._ensure_feature_access(FEATURE, _user(tenant_id), uow)

        assert reader.queried_tenant_ids == [tenant_id]

    @pytest.mark.asyncio
    async def test_does_not_open_or_dispose_the_shared_uow(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        reader = _RecordingReader(_entitlements([FeatureEntity(FEATURE, enabled=True)]))
        _install(monkeypatch, reader, _PlanListRepository([]))
        uow = MagicMock()

        await deps._ensure_feature_access(FEATURE, _user(uuid4()), uow)

        _assert_shared_uow_untouched(uow)

    @pytest.mark.asyncio
    async def test_allowed_feature_does_not_look_for_a_granting_plan(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        reader = _RecordingReader(_entitlements([FeatureEntity(FEATURE, enabled=True)]))
        plan_repository = _PlanListRepository([_plan([FeatureEntity(FEATURE)], PlanTypeEntity.PRO)])
        _install(monkeypatch, reader, plan_repository)
        uow = MagicMock()

        await deps._ensure_feature_access(FEATURE, _user(uuid4()), uow)

        assert plan_repository.list_calls == 0
        _assert_shared_uow_untouched(uow)

    @pytest.mark.asyncio
    async def test_denied_feature_names_the_granting_plan(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        reader = _RecordingReader(_entitlements([FeatureEntity("cattle.read", enabled=True)]))
        plan_repository = _PlanListRepository(
            [
                _plan([FeatureEntity("cattle.read")], PlanTypeEntity.FREE),
                _plan([FeatureEntity(FEATURE)], PlanTypeEntity.ENTERPRISE),
                _plan([FeatureEntity(FEATURE)], PlanTypeEntity.PRO),
            ]
        )
        _install(monkeypatch, reader, plan_repository)
        uow = MagicMock()

        with pytest.raises(PlanRequiredError) as exc_info:
            await deps._ensure_feature_access(FEATURE, _user(uuid4()), uow)

        assert exc_info.value.message == "Esta funcionalidad requiere el plan PRO"
        assert exc_info.value.details == [
            {"field": "plan_type", "message": "actual: free, requerido: pro"},
        ]
        _assert_shared_uow_untouched(uow)

    @pytest.mark.asyncio
    async def test_denies_when_the_tenant_has_no_subscription(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """No subscription -> the plan-agnostic 403, never "buy the FREE plan".

        The tenant's current plan is unknown, so no granting plan is named and
        the plan catalog is never queried: telling a subscriptionless tenant to
        buy the FREE plan would be wrong.
        """
        tenant_id = uuid4()
        reader = _RecordingReader(None)
        plan_repository = _PlanListRepository([_plan([FeatureEntity(FEATURE, enabled=True)], PlanTypeEntity.PRO)])
        _install(monkeypatch, reader, plan_repository)
        uow = MagicMock()

        with pytest.raises(PlanRequiredError) as exc_info:
            await deps._ensure_feature_access(FEATURE, _user(tenant_id), uow)

        assert exc_info.value.error_code == "plan_required_error"
        assert exc_info.value.message == "Esta funcionalidad requiere un plan superior"
        assert exc_info.value.details == []
        assert exc_info.value.plan_name is None
        assert exc_info.value.current_plan is None
        assert plan_repository.list_calls == 0
        assert reader.queried_tenant_ids == [tenant_id]
        _assert_shared_uow_untouched(uow)

    @pytest.mark.asyncio
    async def test_known_current_plan_still_names_the_granting_plan(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A known current plan keeps the plan-specific payload (S3)."""
        reader = _RecordingReader(
            _entitlements([FeatureEntity("cattle.read", enabled=True)], plan_type=PlanTypeEntity.FREE),
        )
        plan_repository = _PlanListRepository([_plan([FeatureEntity(FEATURE, enabled=True)], PlanTypeEntity.PRO)])
        _install(monkeypatch, reader, plan_repository)
        uow = MagicMock()

        with pytest.raises(PlanRequiredError) as exc_info:
            await deps._ensure_feature_access(FEATURE, _user(uuid4()), uow)

        assert exc_info.value.error_code == "plan_required_error"
        assert exc_info.value.message == "Esta funcionalidad requiere el plan PRO"
        assert exc_info.value.details == [
            {"field": "plan_type", "message": "actual: free, requerido: pro"},
        ]
        assert plan_repository.list_calls == 1
        _assert_shared_uow_untouched(uow)

    @pytest.mark.asyncio
    async def test_known_plan_without_a_granting_plan_omits_the_details(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Known plan, but no catalog plan grants the feature: no target plan."""
        reader = _RecordingReader(_entitlements([FeatureEntity("cattle.read", enabled=True)]))
        plan_repository = _PlanListRepository([])
        _install(monkeypatch, reader, plan_repository)
        uow = MagicMock()

        with pytest.raises(PlanRequiredError) as exc_info:
            await deps._ensure_feature_access(FEATURE, _user(uuid4()), uow)

        assert exc_info.value.message == "Esta funcionalidad requiere un plan superior"
        assert exc_info.value.details == []
        assert exc_info.value.plan_name is None
        assert exc_info.value.current_plan == "free"
        _assert_shared_uow_untouched(uow)

    @pytest.mark.asyncio
    async def test_denies_without_querying_when_the_user_has_no_tenant(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        reader = _RecordingReader(_entitlements([FeatureEntity(FEATURE, enabled=True)]))
        _install(monkeypatch, reader, _PlanListRepository([]))
        uow = MagicMock()

        with pytest.raises(PlanRequiredError):
            await deps._ensure_feature_access(FEATURE, _user(None), uow)

        assert reader.queried_tenant_ids == []
        _assert_shared_uow_untouched(uow)


class TestRequireFeatureFactory:
    """``require_feature`` mirrors ``require_role``: a factory returning Depends."""

    def test_returns_a_fastapi_dependency(self) -> None:
        dependency = deps.require_feature(FEATURE)

        assert isinstance(dependency, params.Depends)
        assert callable(dependency.dependency)

    def test_dependency_carries_the_feature_key(self) -> None:
        dependency: Any = deps.require_feature(FEATURE)

        assert dependency.dependency.__closure__ is not None
        assert FEATURE in [cell.cell_contents for cell in dependency.dependency.__closure__]
