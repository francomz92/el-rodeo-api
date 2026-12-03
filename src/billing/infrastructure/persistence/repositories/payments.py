"""Implementación SQLAlchemy de IPaymentRepository."""

from uuid import UUID

from sqlalchemy import RowMapping, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.billing.domain.entities.payments import PaymentEntity
from src.billing.domain.repositories import IPaymentRepository
from src.billing.infrastructure.persistence.models import Payment as PaymentModel
from src.billing.infrastructure.persistence.repositories.mappers import build_payment
from src.common.application.pagination.cursor import cursor_uuid, decode_cursor

_LISTING_COLUMNS = (
    PaymentModel.id,
    PaymentModel.tenant_id,
    PaymentModel.subscription_id,
    PaymentModel.mp_payment_id,
    PaymentModel.mp_preference_id,
    PaymentModel.status,
    PaymentModel.amount,
    PaymentModel.currency,
    PaymentModel.description,
    PaymentModel.payment_method,
    PaymentModel.installments,
    PaymentModel.paid_at,
    PaymentModel.created_at,
    PaymentModel.updated_at,
)


class PaymentRepository(IPaymentRepository):
    """Implementación async SQLAlchemy de IPaymentRepository.

    El alcance por tenant es explícito en cada query: las sentencias con alcance de
    tenant llevan ``tenant_id`` en su clausura WHERE. Este repository
    deliberadamente NO hereda de ``TenantAwareRepository``: nunca llamó a
    ``_filter_tenant``, así que la clase base y el flag ``bypass_filter`` que
    arrastraba eran inertes aquí (F2-4 map #8, odd/tasks/billing-refactor.md).
    """

    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def create(self, payment: PaymentEntity) -> PaymentEntity:
        """Persiste un pago nuevo y lo devuelve."""
        stmt = (
            insert(PaymentModel)
            .values(
                {
                    PaymentModel.id: payment.id,
                    PaymentModel.tenant_id: payment.tenant_id,
                    PaymentModel.subscription_id: payment.subscription_id,
                    PaymentModel.mp_payment_id: payment.mp_payment_id,
                    PaymentModel.mp_preference_id: payment.mp_preference_id,
                    PaymentModel.status: payment.status.value,
                    PaymentModel.amount: payment.amount,
                    PaymentModel.currency: payment.currency,
                    PaymentModel.description: payment.description,
                    PaymentModel.payment_method: (
                        f"{payment.payment_method.card_brand}|{payment.payment_method.payment_type_id}" if payment.payment_method else None
                    ),
                    PaymentModel.installments: payment.installments,
                    PaymentModel.paid_at: payment.paid_at,
                }
            )
            .returning(PaymentModel.id)
        )
        result = await self.db.execute(stmt)
        payment_id = result.scalar_one()
        return await self.get_by_id(payment_id)  # type: ignore

    async def get_by_id(self, id: UUID) -> PaymentEntity | None:
        """Recupera un pago por su UUID, o None."""
        stmt = select(
            PaymentModel.id,
            PaymentModel.tenant_id,
            PaymentModel.subscription_id,
            PaymentModel.mp_payment_id,
            PaymentModel.mp_preference_id,
            PaymentModel.status,
            PaymentModel.amount,
            PaymentModel.currency,
            PaymentModel.description,
            PaymentModel.payment_method,
            PaymentModel.installments,
            PaymentModel.paid_at,
            PaymentModel.created_at,
            PaymentModel.updated_at,
        ).where(PaymentModel.id == id)
        result = await self.db.execute(stmt)
        row = result.mappings().one_or_none()
        return self._build_entity(row) if row else None

    async def get_by_mp_payment_id(self, mp_payment_id: str) -> PaymentEntity | None:
        """Recupera un pago por su ID de pago de MercadoPago, o None."""
        stmt = select(
            PaymentModel.id,
            PaymentModel.tenant_id,
            PaymentModel.subscription_id,
            PaymentModel.mp_payment_id,
            PaymentModel.mp_preference_id,
            PaymentModel.status,
            PaymentModel.amount,
            PaymentModel.currency,
            PaymentModel.description,
            PaymentModel.payment_method,
            PaymentModel.installments,
            PaymentModel.paid_at,
            PaymentModel.created_at,
            PaymentModel.updated_at,
        ).where(PaymentModel.mp_payment_id == mp_payment_id)
        result = await self.db.execute(stmt)
        row = result.mappings().one_or_none()
        return self._build_entity(row) if row else None

    async def list_by_tenant(
        self,
        tenant_id: UUID,
        limit: int,
        offset: int = 0,
        order_by: str = "id",
        cursor: str | None = None,
    ) -> tuple[list[PaymentEntity], int, bool]:
        """Página keyset de pagos con alcance de tenant. Devuelve (items, total, has_next)."""
        # ── Resolución explícita de la columna de orden ─────────────
        # El catálogo de queries compartido también permite "name", que la tabla de
        # pagos no tiene; se mapean solo las columnas que existen en este modelo y se
        # cae a id para que el orden y el keyset sigan coherentes (el string crudo de
        # order_by nunca llega a .order_by()).
        order_column = {
            "id": PaymentModel.id,
            "created_at": PaymentModel.created_at,
            "updated_at": PaymentModel.updated_at,
        }.get(order_by, PaymentModel.id)

        # ── Conteo del total (de todo el filtro, no por cursor) ─────
        count_stmt = select(func.count()).select_from(PaymentModel).where(PaymentModel.tenant_id == tenant_id)
        total_result = await self.db.execute(count_stmt)
        total = total_result.scalar() or 0

        # ── Query de datos ──────────────────────────────────────────
        if cursor is not None:
            cursor_data = decode_cursor(cursor)
            cursor_id = cursor_uuid(cursor_data)
            # El token lleva id + sort_value, pero aquí solo se aplica la comparación
            # por id (misma limitación que animals).
            stmt = (
                select(
                    *_LISTING_COLUMNS,
                )
                .where(PaymentModel.tenant_id == tenant_id, PaymentModel.id > cursor_id)
                .order_by(order_column)
                .limit(limit + 1)  # se trae uno de más para detectar la página siguiente
            )
        else:
            stmt = (
                select(
                    *_LISTING_COLUMNS,
                )
                .where(PaymentModel.tenant_id == tenant_id)
                .order_by(order_column)
                .offset(offset)
                .limit(limit + 1)  # se trae uno de más para detectar la página siguiente
            )
        result = await self.db.execute(stmt)
        rows = result.mappings().all()

        # Ambos modos traen una fila de más (limit+1) para que has_next siempre sea
        # observable: la primera página también debe entregarle al FE el next_cursor.
        has_next = len(rows) > limit
        if has_next:
            rows = rows[:limit]

        items = [self._build_entity(row) for row in rows]
        return items, total, has_next

    @staticmethod
    def _build_entity(row: RowMapping) -> PaymentEntity:
        """Construye una entidad de dominio PaymentEntity a partir de un row mapping."""
        return build_payment(row)
