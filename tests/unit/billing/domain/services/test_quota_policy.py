"""Tests for the pure quota policy (odd/tasks/pro-feature-gate.md S7).

The policy owns the quota decision and takes already-resolved values: the
matching quota (or None), the current usage and the requested delta. It must
never touch a repository, a unit of work or the event loop's I/O.
"""

import pytest

from src.billing.domain.entities.plans import QuotaEntity
from src.billing.domain.exceptions import QuotaExceededException
from src.billing.domain.services.quota_policy import enforce_quota


class TestEnforceQuotaBoundaries:
    """Boundary cases of the quota rule."""

    def test_exactly_at_limit_is_allowed(self) -> None:
        """current_usage + delta == limit still fits the quota."""
        enforce_quota(
            quota=QuotaEntity(name="animals", limit=50),
            current_usage=49,
            delta=1,
            resource_name="animals",
        )

    def test_one_over_limit_raises_with_the_canonical_payload(self) -> None:
        """limit + 1 raises the existing exception with its message format."""
        with pytest.raises(QuotaExceededException) as exc_info:
            enforce_quota(
                quota=QuotaEntity(name="animals", limit=50),
                current_usage=50,
                delta=1,
                resource_name="animals",
            )

        error = exc_info.value
        assert error.resource_name == "animals"
        assert error.limit == 50
        assert error.current_usage == 50
        assert str(error) == "Cuota 'animals' excedida: 50 en uso, límite 50"

    def test_unlimited_quota_never_raises(self) -> None:
        """limit == -1 means unlimited, regardless of usage and delta."""
        enforce_quota(
            quota=QuotaEntity(name="animals", limit=-1),
            current_usage=10_000,
            delta=10_000,
            resource_name="animals",
        )

    def test_absent_quota_allows_usage(self) -> None:
        """A resource the plan does not define is not limited."""
        enforce_quota(
            quota=None,
            current_usage=10_000,
            delta=10_000,
            resource_name="vet_visits",
        )
