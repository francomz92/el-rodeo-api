"""Tests for PlanType, Feature, Quota, and Plan domain entities."""

from decimal import Decimal
from uuid import uuid4

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.entities.plans import FeatureEntity, PlanEntity, QuotaEntity
from src.billing.domain.value_objects.payment_value_objects import MoneyVO


class TestPlanType:
    """Task 1.1: PlanTypeEntity enum."""

    def test_values(self) -> None:
        assert PlanTypeEntity.FREE == "free"
        assert PlanTypeEntity.PRO == "pro"
        assert PlanTypeEntity.ENTERPRISE == "enterprise"

    def test_string_conversion(self) -> None:
        assert str(PlanTypeEntity.FREE) == "free"
        assert str(PlanTypeEntity.PRO) == "pro"
        assert str(PlanTypeEntity.ENTERPRISE) == "enterprise"

    def test_membership(self) -> None:
        assert PlanTypeEntity("free") is PlanTypeEntity.FREE
        assert PlanTypeEntity("pro") is PlanTypeEntity.PRO
        assert PlanTypeEntity("enterprise") is PlanTypeEntity.ENTERPRISE


class TestFeature:
    """Task 1.2: FeatureEntity dataclass."""

    def test_construct(self) -> None:
        feature = FeatureEntity(name="csv_export")
        assert feature.name == "csv_export"
        assert feature.enabled is True

    def test_default_enabled(self) -> None:
        feature = FeatureEntity(name="csv_export", enabled=False)
        assert feature.enabled is False


class TestQuota:
    """Task 1.3: QuotaEntity dataclass."""

    def test_construct(self) -> None:
        quota = QuotaEntity(name="animals", limit=50, description="Max animals per tenant")
        assert quota.name == "animals"
        assert quota.limit == 50
        assert quota.description == "Max animals per tenant"

    def test_unlimited_minus_one(self) -> None:
        quota = QuotaEntity(name="animals", limit=-1)
        assert quota.limit == -1

    def test_default_description(self) -> None:
        quota = QuotaEntity(name="animals", limit=50)
        assert quota.description == ""


class TestPlan:
    """Task 1.4: PlanEntity dataclass."""

    def test_construct_with_features_and_quotas(self) -> None:
        plan_id = uuid4()
        features = [FeatureEntity(name="csv_export"), FeatureEntity(name="api_access")]
        quotas = [QuotaEntity(name="animals", limit=50), QuotaEntity(name="users", limit=5)]
        plan = PlanEntity(
            id=plan_id,
            plan_type=PlanTypeEntity.PRO,
            name="Pro",
            description="Pro plan",
            features=features,
            quotas=quotas,
            price_monthly=MoneyVO(amount=Decimal("29.99")),
            price_yearly=MoneyVO(amount=Decimal("299.99")),
        )
        assert plan.id == plan_id
        assert plan.plan_type == PlanTypeEntity.PRO
        assert plan.name == "Pro"
        assert plan.description == "Pro plan"
        assert plan.features == features
        assert plan.quotas == quotas
        assert plan.price_monthly == MoneyVO(amount=Decimal("29.99"))
        assert plan.price_yearly == MoneyVO(amount=Decimal("299.99"))
        assert plan.is_active is True

    def test_free_plan_defaults(self) -> None:
        plan_id = uuid4()
        plan = PlanEntity(
            id=plan_id,
            plan_type=PlanTypeEntity.FREE,
            name="Free",
            description="Free tier",
            features=[],
            quotas=[],
        )
        assert plan.price_monthly is None
        assert plan.price_yearly is None
        assert plan.is_active is True
