"""Wiring tests for the quota dependency provider (S5/S7).

The provider must build counters on the UoW's already-open session — never a
new database session or a second unit of work — and hand the case a resolver
keyed by resource name.
"""

from unittest.mock import MagicMock

from src.auth.infrastructure.adapters.user_usage_counter import UserUsageCounter
from src.billing.application.uses_cases.quota_cases.check_quota_case import (
    CheckQuotaCase,
)
from src.billing.infrastructure.presentation.dependencies.quota_dependencies import (
    _build_usage_counter_resolver,
    _get_check_quota_case,
)
from src.cattle.infrastructure.adapters.animal_usage_counter import AnimalUsageCounter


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
