"""ListPaymentsCase — historial de pagos paginado por cursor y con aislamiento por tenant."""

from uuid import UUID

from src.billing.domain.entities.payments import PaymentEntity
from src.billing.domain.repositories import IPaymentRepository
from src.common.application.ports.uow import IUoW


class ListPaymentsCase:
    """Use case para listar el historial de pagos de un tenant.

    Todas las consultas están acotadas al tenant solicitante para hacer cumplir
    el aislamiento entre tenants.
    """

    def __init__(self, uow: IUoW) -> None:
        self.uow = uow

    async def execute(
        self,
        tenant_id: UUID,
        limit: int,
        offset: int = 0,
        order_by: str = "id",
        cursor: str | None = None,
    ) -> tuple[list[PaymentEntity], int, bool]:
        """Devuelve una página keyset de pagos de un tenant.

        Args:
            tenant_id: El tenant cuyos pagos se listan.
            limit: Cantidad máxima de filas a devolver (el repository pide limit + 1).
            offset: Filas a saltear antes de la página (se ignora si hay cursor).
            order_by: Columna de orden; se mapea a una columna de Payment (fallback a id).
            cursor: Token de continuación opaco de una página anterior.

        Returns:
            Una tupla ``(payments, total_count, has_next)``.
        """
        async with self.uow as uow:
            payment_repo = uow.get_repository(IPaymentRepository)
            return await payment_repo.list_by_tenant(
                tenant_id,
                limit=limit,
                offset=offset,
                order_by=order_by,
                cursor=cursor,
            )
