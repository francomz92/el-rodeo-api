"""HandlePaymentNotificationCase — procesa una notificación de pago de MercadoPago."""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from src.billing.domain.constants.payments import PaymentStatus
from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.payments import PaymentEntity
from src.billing.domain.events.payment_events import PaymentFailed, PaymentReceived
from src.billing.domain.exceptions import PaymentGatewayError
from src.billing.domain.repositories import (
    IPaymentGateway,
    IPaymentRepository,
    IPlanRepository,
    ISubscriptionRepository,
)
from src.common.application.ports.uow import IUoW, IUoWFactory
from src.common.domain.ports.event_bus import IEventBus
from src.common.utils import log
from src.common.utils.date_utils import get_current_datetime


class HandlePaymentNotificationCase:
    """Procesa una notificación de pago de MercadoPago."""

    def __init__(
        self,
        gateway: IPaymentGateway,
        plan_repo: IPlanRepository,
        uow_factory: IUoWFactory,
        build_event_bus: Callable[[IUoW], IEventBus],
    ) -> None:
        self._gateway = gateway
        self._plan_repo = plan_repo
        self._uow_factory = uow_factory
        self._build_event_bus = build_event_bus

    async def execute(self, payment_id: str) -> None:
        """Obtiene, persiste y despacha los eventos de una notificación de pago."""
        async with self._uow_factory() as uow:
            payment_repo = uow.get_repository(IPaymentRepository)
            sub_repo = uow.get_repository(ISubscriptionRepository)

            existing = await payment_repo.get_by_mp_payment_id(payment_id)
            if existing is not None:
                return

            payment_result = await self._gateway.get_payment(payment_id)

            tenant_id: UUID | None = None
            subscription_id: UUID | None = None

            external_ref = payment_result.external_reference
            if external_ref and ":" in external_ref:
                tenant_part = external_ref.split(":")[0]
                try:
                    tenant_id = UUID(tenant_part)
                except ValueError:
                    tenant_id = None

            if tenant_id is not None:
                sub = await sub_repo.get_current_by_tenant(tenant_id)
                if sub is not None:
                    subscription_id = sub.id

            if tenant_id is None or subscription_id is None:
                raise PaymentGatewayError(
                    message=(f"No se pudo resolver el tenant/suscripción para el pago {payment_id}. external_reference={external_ref!r}"),
                    status_code=400,
                )

            amount = payment_result.transaction_amount or Decimal("0.00")

            payment = PaymentEntity(
                tenant_id=tenant_id,
                subscription_id=subscription_id,
                status=payment_result.status,
                amount=amount,
                mp_payment_id=payment_id,
                mp_preference_id=None,
                paid_at=(get_current_datetime() if payment_result.status == PaymentStatus.APPROVED else None),
            )
            await payment_repo.create(payment)

            if payment_result.status == PaymentStatus.APPROVED:
                sub = await sub_repo.get_by_id(subscription_id)

                next_billing_date: datetime | None = None
                plan_type_str: str | None = None
                if sub is not None:
                    next_billing_date = sub.current_period_end
                    # Resuelve plan_type desde external_reference: "{tenant_id}:{plan_type}"
                    resolved_plan_id = sub.plan_id
                    if external_ref and ":" in external_ref:
                        candidate = external_ref.split(":")[-1]
                        try:
                            plan_enum = PlanTypeEntity(candidate)
                            plan = await self._plan_repo.get_by_plan_type(plan_enum)
                            if plan is not None:
                                resolved_plan_id = plan.id
                                plan_type_str = str(plan.plan_type)
                        except ValueError:
                            pass

                    now = get_current_datetime()
                    # Correlaciona el último id de pago de MP a través de los
                    # metadatos de la suscripción; ``gateway_preference_id``
                    # (columna mp_preference_id) conserva su significado de
                    # id de preferencia.
                    updated = replace(
                        sub,
                        status=SubscriptionStatus.ACTIVE,
                        plan_id=resolved_plan_id,
                        current_period_start=now,
                        current_period_end=now + timedelta(days=30),
                        metadata={**(sub.metadata or {}), "last_payment_id": str(payment_result.id)},
                    )
                    await sub_repo.update(updated)

                bus = self._build_event_bus(uow)

                payment_received = PaymentReceived(
                    aggregate_id=payment.id,
                    payment_id=payment.id,
                    amount=amount,
                    currency="ARS",
                    tenant_id=tenant_id,
                    plan_type=plan_type_str,
                    next_billing_date=next_billing_date,
                )
                await bus.dispatch(payment_received)

            elif payment_result.status in (
                PaymentStatus.REJECTED,
                PaymentStatus.CANCELED,
                PaymentStatus.REFUNDED,
                PaymentStatus.CHARGED_BACK,
            ):
                sub = await sub_repo.get_by_id(subscription_id)

                # Para las suscripciones gestionadas por MP, no se pasa a PAST_DUE
                # por rechazos individuales de topic=payment — MP maneja su
                # propio ciclo de reintentos
                if sub is not None and sub.gateway_subscription_id is not None:
                    log.info(
                        "payment rejection for MP-managed sub {} — deferring PAST_DUE to MP retry exhaustion",
                        sub.id,
                    )
                elif sub is not None and sub.status == SubscriptionStatus.ACTIVE:
                    updated = replace(
                        sub,
                        status=SubscriptionStatus.PAST_DUE,
                    )
                    await sub_repo.update(updated)

                    # Emite el evento PaymentFailed para las suscripciones legacy
                    plan_type_str_fail: str | None = None
                    if external_ref and ":" in external_ref:
                        candidate = external_ref.split(":")[-1]
                        try:
                            plan_type_str_fail = str(PlanTypeEntity(candidate))
                        except ValueError:
                            plan_type_str_fail = candidate

                    bus = self._build_event_bus(uow)
                    payment_failed = PaymentFailed(
                        aggregate_id=payment.id,
                        payment_id=payment.id,
                        tenant_id=tenant_id,
                        subscription_id=subscription_id,
                        plan_type=plan_type_str_fail,
                        amount=amount,
                        failure_reason=payment_result.status.value,
                    )
                    await bus.dispatch(payment_failed)

            await uow.commit()
