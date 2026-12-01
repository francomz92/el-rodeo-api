"""Decision tests for the feature gate (odd/tasks/pro-feature-gate.md S9).

``is_feature_entitled``/``ensure_feature_entitled`` are pure: they receive the
already-resolved entitlements (plan + subscription) and decide with no I/O.
Every denial branch fails closed.
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from src.billing.application.ports.tenant_entitlements import (
    TenantEntitlements,
    ensure_feature_entitled,
    is_feature_entitled,
)
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.plans import FeatureEntity, PlanEntity
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.billing.domain.exceptions import PlanRequiredError

FEATURE = "reports.export"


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


def _subscription(
    status: SubscriptionStatus = SubscriptionStatus.ACTIVE,
    current_period_end: datetime | None = None,
) -> SubscriptionEntity:
    now = datetime.now(tz=timezone.utc)
    return SubscriptionEntity(
        id=uuid4(),
        tenant_id=uuid4(),
        plan_id=uuid4(),
        status=status,
        current_period_start=now - timedelta(days=10),
        current_period_end=current_period_end or now + timedelta(days=20),
    )


def _entitlements(
    features: list[FeatureEntity],
    status: SubscriptionStatus = SubscriptionStatus.ACTIVE,
    plan_type: PlanTypeEntity = PlanTypeEntity.FREE,
) -> TenantEntitlements:
    return TenantEntitlements(
        plan=_plan(features, plan_type),
        subscription=_subscription(status),
        evaluated_at=datetime.now(tz=timezone.utc),
    )


class TestFeatureGateDecision:
    """The five branches of the gate rule, plus the active-status variants."""

    def test_denies_when_entitlements_cannot_be_resolved(self) -> None:
        """No subscription or no resolvable plan: fail closed (S9)."""
        assert is_feature_entitled(None, FEATURE) is False

    @pytest.mark.parametrize(
        "status",
        [
            SubscriptionStatus.EXPIRED,
            SubscriptionStatus.CANCELED,
            SubscriptionStatus.PAST_DUE,
        ],
    )
    def test_denies_when_subscription_is_not_active(
        self,
        status: SubscriptionStatus,
    ) -> None:
        """An inactive subscription denies even a feature the plan grants (S6)."""
        entitlements = _entitlements([FeatureEntity(FEATURE, enabled=True)], status=status)

        assert is_feature_entitled(entitlements, FEATURE) is False

    def test_denies_when_active_subscription_passed_its_period_end(self) -> None:
        """S6: ACTIVE is not enough — the current period must still be running."""
        entitlements = TenantEntitlements(
            plan=_plan([FeatureEntity(FEATURE, enabled=True)]),
            subscription=_subscription(
                SubscriptionStatus.ACTIVE,
                current_period_end=datetime.now(tz=timezone.utc) - timedelta(days=1),
            ),
            evaluated_at=datetime.now(tz=timezone.utc),
        )

        assert is_feature_entitled(entitlements, FEATURE) is False

    def test_denies_when_trial_passed_its_trial_end(self) -> None:
        """S7: TRIAL rows need no current_period_end — trial_end decides."""
        now = datetime.now(tz=timezone.utc)
        entitlements = TenantEntitlements(
            plan=_plan([FeatureEntity(FEATURE, enabled=True)]),
            subscription=SubscriptionEntity(
                id=uuid4(),
                tenant_id=uuid4(),
                plan_id=uuid4(),
                status=SubscriptionStatus.TRIAL,
                current_period_start=now - timedelta(days=20),
                current_period_end=None,
                trial_end=now - timedelta(days=1),
            ),
            evaluated_at=now,
        )

        assert is_feature_entitled(entitlements, FEATURE) is False

    def test_denies_from_the_read_instant_not_the_process_clock(self) -> None:
        """R1: a read taken after trial_end denies even when the process clock lags."""
        now = datetime.now(tz=timezone.utc)
        trial_end = now + timedelta(days=5)
        entitlements = TenantEntitlements(
            plan=_plan([FeatureEntity(FEATURE, enabled=True)]),
            subscription=SubscriptionEntity(
                id=uuid4(),
                tenant_id=uuid4(),
                plan_id=uuid4(),
                status=SubscriptionStatus.TRIAL,
                current_period_start=now - timedelta(days=9),
                current_period_end=None,
                trial_end=trial_end,
            ),
            evaluated_at=trial_end + timedelta(minutes=1),
        )

        assert is_feature_entitled(entitlements, FEATURE) is False

    def test_denies_when_feature_is_absent_from_the_plan(self) -> None:
        entitlements = _entitlements([FeatureEntity("cattle.read", enabled=True)])

        assert is_feature_entitled(entitlements, FEATURE) is False

    def test_denies_when_feature_is_present_but_disabled(self) -> None:
        """``enabled: false`` is a denial, identical to an absent feature (S9)."""
        entitlements = _entitlements([FeatureEntity(FEATURE, enabled=False)])

        assert is_feature_entitled(entitlements, FEATURE) is False

    def test_allows_when_feature_is_present_and_enabled(self) -> None:
        entitlements = _entitlements([FeatureEntity(FEATURE, enabled=True)])

        assert is_feature_entitled(entitlements, FEATURE) is True

    def test_allows_when_subscription_is_on_trial(self) -> None:
        """TRIAL is an active status, so the gate allows it."""
        entitlements = _entitlements(
            [FeatureEntity(FEATURE, enabled=True)],
            status=SubscriptionStatus.TRIAL,
        )

        assert is_feature_entitled(entitlements, FEATURE) is True


class TestEnsureFeatureEntitled:
    """The raising wrapper raises PlanRequiredError with the S3 payload."""

    def test_returns_silently_when_allowed(self) -> None:
        entitlements = _entitlements([FeatureEntity(FEATURE, enabled=True)])

        assert ensure_feature_entitled(entitlements, FEATURE, plan_name="PRO") is None

    def test_disabled_feature_is_denied_exactly_like_an_absent_feature(self) -> None:
        absent = _entitlements([FeatureEntity("cattle.read", enabled=True)])
        disabled = _entitlements([FeatureEntity(FEATURE, enabled=False)])

        with pytest.raises(PlanRequiredError) as absent_exc:
            ensure_feature_entitled(absent, FEATURE, plan_name="PRO")
        with pytest.raises(PlanRequiredError) as disabled_exc:
            ensure_feature_entitled(disabled, FEATURE, plan_name="PRO")

        assert absent_exc.value.message == disabled_exc.value.message
        assert absent_exc.value.details == disabled_exc.value.details
        assert absent_exc.value.error_code == disabled_exc.value.error_code

    def test_denial_carries_current_plan_and_required_plan(self) -> None:
        entitlements = _entitlements([FeatureEntity("cattle.read", enabled=True)])

        with pytest.raises(PlanRequiredError) as exc_info:
            ensure_feature_entitled(entitlements, FEATURE, plan_name="PRO")

        error = exc_info.value
        assert error.message == "Esta funcionalidad requiere el plan PRO"
        assert error.details == [
            {"field": "plan_type", "message": "actual: free, requerido: pro"},
        ]

    def test_denial_without_resolvable_entitlements_omits_the_actual_plan(self) -> None:
        with pytest.raises(PlanRequiredError) as exc_info:
            ensure_feature_entitled(None, FEATURE, plan_name="PRO")

        error = exc_info.value
        assert error.details == [{"field": "plan_type", "message": "requerido: pro"}]

    def test_denial_without_a_granting_plan_omits_the_details(self) -> None:
        entitlements = _entitlements([FeatureEntity(FEATURE, enabled=False)])

        with pytest.raises(PlanRequiredError) as exc_info:
            ensure_feature_entitled(entitlements, FEATURE)

        error = exc_info.value
        assert error.message == "Esta funcionalidad requiere un plan superior"
        assert error.details == []

    def test_inactive_subscription_denial_reports_the_current_plan(self) -> None:
        entitlements = _entitlements(
            [FeatureEntity(FEATURE, enabled=True)],
            status=SubscriptionStatus.EXPIRED,
            plan_type=PlanTypeEntity.PRO,
        )

        with pytest.raises(PlanRequiredError) as exc_info:
            ensure_feature_entitled(entitlements, FEATURE, plan_name="ENTERPRISE")

        assert exc_info.value.details == [
            {"field": "plan_type", "message": "actual: pro, requerido: enterprise"},
        ]
