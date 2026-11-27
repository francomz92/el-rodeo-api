"""Tests for the pure quota policy (odd/tasks/pro-feature-gate.md S7).

The policy owns the quota decision and takes already-resolved values: the
matching quota (or None), the current usage and the requested delta. It must
never touch a repository, a unit of work or the event loop's I/O.
"""

import pytest

from src.billing.domain.entities.plans import QuotaEntity
from src.billing.domain.exceptions import QuotaExceededException
from src.billing.domain.services.quota_policy import QuotaOperation, enforce_quota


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

    def test_growth_is_the_default_operation(self) -> None:
        """PRESERVE: a caller that names no operation keeps the grow rule."""
        with pytest.raises(QuotaExceededException):
            enforce_quota(
                quota=QuotaEntity(name="animals", limit=15),
                current_usage=15,
                delta=1,
                resource_name="animals",
            )


class TestReadOnlyModeAboveTheLimit:
    """S2/S9 (odd/tasks/quota-enforcement.md): only reductions survive the limit.

    Read-only mode starts *above* the limit: at the limit a growth is still
    rejected (it would exceed it) but an edit that changes nothing is not.
    """

    def test_growth_at_the_limit_is_rejected(self) -> None:
        """One more animal on a full plan does not fit."""
        with pytest.raises(QuotaExceededException):
            enforce_quota(
                quota=QuotaEntity(name="animals", limit=15),
                current_usage=15,
                delta=1,
                resource_name="animals",
                operation=QuotaOperation.GROW,
            )

    def test_neutral_write_at_the_limit_is_allowed(self) -> None:
        """Editing animal data at the limit is not read-only mode yet."""
        enforce_quota(
            quota=QuotaEntity(name="animals", limit=15),
            current_usage=15,
            delta=0,
            resource_name="animals",
            operation=QuotaOperation.NEUTRAL,
        )

    def test_neutral_write_above_the_limit_is_rejected(self) -> None:
        """Above the limit every write that does not reduce usage is blocked."""
        with pytest.raises(QuotaExceededException) as exc_info:
            enforce_quota(
                quota=QuotaEntity(name="animals", limit=15),
                current_usage=16,
                delta=0,
                resource_name="animals",
                operation=QuotaOperation.NEUTRAL,
            )

        error = exc_info.value
        assert error.limit == 15
        assert error.current_usage == 16

    def test_neutral_write_ignores_the_requested_delta(self) -> None:
        """An edit never changes usage, so a stray delta cannot re-open the gate."""
        with pytest.raises(QuotaExceededException):
            enforce_quota(
                quota=QuotaEntity(name="animals", limit=15),
                current_usage=16,
                delta=5,
                resource_name="animals",
                operation=QuotaOperation.NEUTRAL,
            )

    def test_shrink_above_the_limit_is_allowed(self) -> None:
        """S2: without this exception a tenant above the limit cannot regularise itself."""
        enforce_quota(
            quota=QuotaEntity(name="animals", limit=15),
            current_usage=100,
            delta=-1,
            resource_name="animals",
            operation=QuotaOperation.SHRINK,
        )

    def test_shrink_is_allowed_even_with_a_positive_delta(self) -> None:
        """The operation, not the caller's delta, decides that a reduction passes."""
        enforce_quota(
            quota=QuotaEntity(name="animals", limit=15),
            current_usage=100,
            delta=1,
            resource_name="animals",
            operation=QuotaOperation.SHRINK,
        )
