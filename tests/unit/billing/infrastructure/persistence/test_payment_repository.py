"""F2-4 map #8 (odd/tasks/billing-refactor.md): PaymentRepository tenant scoping.

The billing repositories filter ``tenant_id`` explicitly per query instead of
inheriting ``TenantAwareRepository`` (whose ``_filter_tenant`` they never
called), so they must not inherit the base class either.
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from src.billing.infrastructure.persistence.repositories.payments import (
    PaymentRepository,
)
from src.common.infrastructure.persistence.repositories.tenant_aware_repository import (
    TenantAwareRepository,
)


class TestPaymentRepositoryTenantScoping:
    def setup_method(self) -> None:
        self.session = MagicMock()
        self.session.execute = AsyncMock()
        self.repo = PaymentRepository(session=self.session)

    def test_repo_is_not_tenant_aware(self) -> None:
        assert not issubclass(PaymentRepository, TenantAwareRepository)
        assert not isinstance(self.repo, TenantAwareRepository)

    def test_port_has_no_unpaginated_get_by_tenant(self) -> None:
        """F2-4 map #4: the ambiguous one-row/list ``get_by_tenant`` is gone.

        ``IPaymentRepository.list_by_tenant`` is the only tenant list entry point.
        """
        from src.billing.domain.repositories import IPaymentRepository

        assert not hasattr(IPaymentRepository, "get_by_tenant")

    async def test_list_by_tenant_filters_tenant_id(self) -> None:
        tenant_id = uuid4()

        count_mock = MagicMock()
        count_mock.scalar.return_value = 0
        page_mock = MagicMock()
        page_mock.mappings.return_value.all.return_value = []
        self.session.execute = AsyncMock(side_effect=[count_mock, page_mock])

        items, total, has_next = await self.repo.list_by_tenant(tenant_id, limit=20)

        assert items == []
        assert total == 0
        assert has_next is False
        page_stmt = self.session.execute.await_args.args[0]
        compiled = page_stmt.compile()
        assert "WHERE" in str(compiled)
        assert tenant_id in compiled.params.values()
