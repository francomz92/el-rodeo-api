"""HandleAuthorizedPaymentCase — procesa una notificación de pago autorizado de MercadoPago."""

from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal

from src.billing.domain.constants.payments import PaymentStatus
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.payments import PaymentEntity
from src.billing.domain.events.payment_events import PaymentFailed, PaymentReceived
from src.billing.domain.repositories import (
    IPaymentGateway,
    IPaymentRepository,
    ISubscriptionRepository,
)
from src.common.application.ports.uow import IUoW, IUoWFactory
from src.common.domain.ports.event_bus import IEventBus
from src.common.utils import log
from src.common.utils.date_utils import get_current_datetime


class HandleAuthorizedPaymentCase:
    """Procesa una notificación de pago autorizado de una suscripción de MercadoPago."""

    def __init__(
        self,
        gateway: IPaymentGateway,
        uow_factory: IUoWFactory,
        build_event_bus: Callable[[IUoW], IEventBus],
    ) -> None:
        self._gateway = gateway
        self._uow_factory = uow_factory
        self._build_event_bus = build_event_bus

    async def execute(self, authorized_payment_id: str) -> None:
        """Obtiene, persiste y despacha los eventos de un pago autorizado."""
        async with self._uow_factory() as uow:
            payment_repo = uow.get_repository(IPaymentRepository)
            sub_repo = uow.get_repository(ISubscriptionRepository)

            # Obtiene el pago autorizado desde MP
            auth = await self._gateway.get_authorized_payment(authorized_payment_id)
            mp_payment_id = auth.payment_id or authorized_payment_id

            # Idempotencia: verifica si este mp_payment_id ya fue registrado
            existing = await payment_repo.get_by_mp_payment_id(mp_payment_id)
            if existing is not None:
                return

            amount = auth.transaction_amount or Decimal("0.00")
            payment_status = auth.payment_status

            # Busca la suscripción por el id de suscripción de la pasarela del pago autorizado
            # AuthorizedPaymentResult ahora incluye preapproval_id
            local_sub = await sub_repo.get_by_gateway_subscription_id(auth.preapproval_id)
            if local_sub is None:
                log.warning(
                    "subscription_authorized_payment — no local sub for authorized_payment={}",
                    authorized_payment_id,
                )
                return

            # Crea el registro de pago
            payment = PaymentEntity(
                tenant_id=local_sub.tenant_id,
                subscription_id=local_sub.id,
                status=PaymentStatus.APPROVED if payment_status is PaymentStatus.APPROVED else PaymentStatus.REJECTED,
                amount=amount,
                mp_payment_id=mp_payment_id,
                paid_at=(get_current_datetime() if payment_status is PaymentStatus.APPROVED else None),
                description="Subscription charge",
            )
            await payment_repo.create(payment)

            if payment_status is PaymentStatus.APPROVED:
                # Actualiza las fechas de la suscripción
                updated = replace(
                    local_sub,
                    status=SubscriptionStatus.ACTIVE,
                    next_billing_date=auth.next_billing_date or local_sub.next_billing_date,
                )
                await sub_repo.update(updated)

                # Emite PaymentReceived
                bus = self._build_event_bus(uow)
                event = PaymentReceived(
                    aggregate_id=payment.id,
                    payment_id=payment.id,
                    amount=amount,
                    currency="ARS",
                    tenant_id=local_sub.tenant_id,
                    next_billing_date=auth.next_billing_date,
                )
                await bus.dispatch(event)

            elif payment_status is PaymentStatus.REJECTED:
                # MP agotó los reintentos — se pasa a PAST_DUE
                updated = replace(
                    local_sub,
                    status=SubscriptionStatus.PAST_DUE,
                )
                await sub_repo.update(updated)

                # Emite PaymentFailed
                bus = self._build_event_bus(uow)
                event = PaymentFailed(
                    aggregate_id=payment.id,
                    payment_id=payment.id,
                    tenant_id=local_sub.tenant_id,
                    subscription_id=local_sub.id,
                    amount=amount,
                    failure_reason="MP retry exhaustion",
                )
                await bus.dispatch(event)

            await uow.commit()
