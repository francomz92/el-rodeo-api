"""Tests for PlanRepository — DB-backed row → entity mapping.

The repository used to serve an in-memory seed dict; the refactor moved
plan seed rows to the database, so the repo now takes a session and maps
rows through ``mappers.build_plan``. Assertions below cover that mapping
and the query plumbing against canned DB-shaped rows. The historical seed
price values (FREE 0.00, PRO 15.00/150.00, ENTERPRISE 50.00/500.00) are DB
data, not code, so they are asserted at the seeding/API layer instead.
"""

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.entities.plans import FeatureEntity, PlanEntity, QuotaEntity
from src.billing.domain.value_objects.payment_value_objects import MoneyVO

FREE_ID = uuid4()
PRO_ID = uuid4()
ENTERPRISE_ID = uuid4()


def _row(
    *,
    id: UUID,
    plan_type: str,
    name: str,
    price_monthly: Decimal | None,
    price_yearly: Decimal | None,
    features: list[str] | None = None,
    quotas: list[dict] | None = None,
    is_active: bool = True,
) -> dict:
    """Build a DB-shaped plan row (raw values as they come from SQLAlchemy)."""
    return {
        "id": id,
        "plan_type": plan_type,
        "name": name,
        "description": f"{name} plan",
        "features": features or [],
        "quotas": quotas or [],
        "price_monthly": price_monthly,
        "price_yearly": price_yearly,
        "is_active": is_active,
    }


FREE_ROW = _row(
    id=FREE_ID,
    plan_type="free",
    name="Free",
    price_monthly=Decimal("0.00"),
    price_yearly=None,
    quotas=[{"name": "animals", "limit": 50, "description": "Max animals"}],
)
PRO_ROW = _row(
    id=PRO_ID,
    plan_type="pro",
    name="Pro",
    price_monthly=Decimal("15.00"),
    price_yearly=Decimal("150.00"),
    features=["api_access"],
    quotas=[{"name": "animals", "limit": 500, "description": "Max animals"}],
)
ENTERPRISE_ROW = _row(
    id=ENTERPRISE_ID,
    plan_type="enterprise",
    name="Enterprise",
    price_monthly=Decimal("50.00"),
    price_yearly=Decimal("500.00"),
    features=["api_access", "csv_export"],
    quotas=[{"name": "animals", "limit": 999999, "description": "Max animals"}],
)


class TestPlanRepository:
    """PlanRepository queries the plans table and maps rows to PlanEntity."""

    def setup_method(self) -> None:
        from src.billing.infrastructure.persistence.repositories.plans import (
            PlanRepository,
        )

        self.session = MagicMock()
        self.session.execute = AsyncMock()
        self.repo = PlanRepository(session=self.session)

    def _result(self) -> MagicMock:
        """Configure session.execute to return a result for row mapping."""
        result = MagicMock()
        self.session.execute.return_value = result
        return result

    def test_import_succeeds(self) -> None:
        """PlanRepository can be imported from its new module path."""

    @pytest.mark.asyncio
    async def test_get_by_plan_type_returns_entity(self) -> None:
        """get_by_plan_type(FREE) maps the row to a FREE PlanEntity."""
        self._result().mappings.return_value.one_or_none.return_value = PRO_ROW

        plan = await self.repo.get_by_plan_type(PlanTypeEntity.PRO)

        assert plan is not None
        assert isinstance(plan, PlanEntity)
        assert plan.plan_type == PlanTypeEntity.PRO
        assert plan.name == "Pro"
        self.session.execute.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_get_by_plan_type_returns_none_when_missing(self) -> None:
        """get_by_plan_type returns None when no row matches."""
        self._result().mappings.return_value.one_or_none.return_value = None

        assert await self.repo.get_by_plan_type(PlanTypeEntity.FREE) is None

    @pytest.mark.asyncio
    async def test_list_all_returns_three_plans(self) -> None:
        """list_all() maps every row in the plans table."""
        self._result().mappings.return_value.all.return_value = [
            FREE_ROW,
            PRO_ROW,
            ENTERPRISE_ROW,
        ]

        plans = await self.repo.list_all()

        assert len(plans) == 3
        plan_types = {p.plan_type for p in plans}
        assert plan_types == {PlanTypeEntity.FREE, PlanTypeEntity.PRO, PlanTypeEntity.ENTERPRISE}
        self.session.execute.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_get_by_id_returns_correct_plan(self) -> None:
        """get_by_id returns the plan whose row was found."""
        self._result().mappings.return_value.one_or_none.return_value = ENTERPRISE_ROW

        result = await self.repo.get_by_id(ENTERPRISE_ID)

        assert result is not None
        assert result.id == ENTERPRISE_ID
        assert result.plan_type == PlanTypeEntity.ENTERPRISE

    @pytest.mark.asyncio
    async def test_get_by_id_returns_none_for_unknown(self) -> None:
        """get_by_id returns None for a UUID with no row."""
        self._result().mappings.return_value.one_or_none.return_value = None

        assert await self.repo.get_by_id(uuid4()) is None

    @pytest.mark.asyncio
    async def test_get_by_plan_type_uses_type_safe_lookup(self) -> None:
        """The enum, not a raw string, is what the caller passes in."""
        self._result().mappings.return_value.one_or_none.return_value = FREE_ROW

        plan = await self.repo.get_by_plan_type(PlanTypeEntity.FREE)

        assert plan is not None
        assert plan.plan_type is PlanTypeEntity.FREE

    @pytest.mark.asyncio
    async def test_free_plan_has_zero_price(self) -> None:
        """A zero-priced row maps to MoneyVO(0.00) with no yearly price."""
        self._result().mappings.return_value.one_or_none.return_value = FREE_ROW

        plan = await self.repo.get_by_plan_type(PlanTypeEntity.FREE)

        assert plan is not None
        assert plan.price_monthly is not None
        assert plan.price_monthly.amount == Decimal("0.00")
        assert plan.price_yearly is None

    @pytest.mark.asyncio
    async def test_paid_plan_prices_map_to_money_vo(self) -> None:
        """Numeric price columns map to MoneyVO with the same amount."""
        self._result().mappings.return_value.one_or_none.return_value = PRO_ROW

        plan = await self.repo.get_by_plan_type(PlanTypeEntity.PRO)

        assert plan is not None
        assert plan.price_monthly == MoneyVO(amount=Decimal("15.00"))
        assert plan.price_yearly == MoneyVO(amount=Decimal("150.00"))

    @pytest.mark.asyncio
    async def test_features_and_quotas_map_to_entities(self) -> None:
        """JSONB feature strings and quota dicts map to domain entities."""
        self._result().mappings.return_value.one_or_none.return_value = ENTERPRISE_ROW

        plan = await self.repo.get_by_plan_type(PlanTypeEntity.ENTERPRISE)

        assert plan is not None
        assert plan.features == [FeatureEntity(name="api_access"), FeatureEntity(name="csv_export")]
        assert plan.quotas == [QuotaEntity(name="animals", limit=999999, description="Max animals")]
        assert plan.is_active is True

    @pytest.mark.asyncio
    async def test_build_plan_tolerates_legacy_dual_shape(self) -> None:
        """F2-5 map #8: legacy rows carry dict features and description-less quotas."""
        legacy = _row(
            id=uuid4(),
            plan_type="pro",
            name="Pro",
            price_monthly=Decimal("15.00"),
            price_yearly=None,
            features=[{"name": "api_access", "enabled": True}],
            quotas=[{"name": "animals", "limit": 500}],
        )
        self._result().mappings.return_value.one_or_none.return_value = legacy

        plan = await self.repo.get_by_plan_type(PlanTypeEntity.PRO)

        assert plan is not None
        assert plan.features == [FeatureEntity(name="api_access", enabled=True)]
        assert plan.quotas == [QuotaEntity(name="animals", limit=500, description="")]

    @pytest.mark.asyncio
    async def test_repo_is_plan_repository_port(self) -> None:
        """PlanRepository implements IPlanRepository."""
        from src.billing.domain.repositories import IPlanRepository

        assert isinstance(self.repo, IPlanRepository)
