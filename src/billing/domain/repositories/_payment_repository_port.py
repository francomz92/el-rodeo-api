from abc import abstractmethod
from uuid import UUID

from src.billing.domain.entities.payments import PaymentEntity
from src.common.domain.repository import IRepository


class IPaymentRepository(IRepository):
    @abstractmethod
    async def create(self, payment: PaymentEntity) -> PaymentEntity:
        """Persiste un nuevo pago."""
        raise NotImplementedError

    @abstractmethod
    async def get_by_id(self, id: UUID) -> PaymentEntity | None:
        """Recupera un pago por su UUID, o None."""
        raise NotImplementedError

    @abstractmethod
    async def get_by_mp_payment_id(self, mp_payment_id: str) -> PaymentEntity | None:
        """Recupera un pago por su ID de pago de MercadoPago, o None."""
        raise NotImplementedError

    @abstractmethod
    async def list_by_tenant(
        self,
        tenant_id: UUID,
        limit: int,
        offset: int = 0,
        order_by: str = "id",
        cursor: str | None = None,
    ) -> tuple[list[PaymentEntity], int, bool]:
        """Lista los pagos de un tenant; devuelve ``(items, total_count, has_next)``.

        Con ``cursor``, la página continúa después de ese token opaco (keyset
        sobre el id de los pagos); ``total`` siempre cuenta todas las filas que
        coinciden con el alcance del tenant, independientemente del corte por
        cursor.
        """
        raise NotImplementedError
