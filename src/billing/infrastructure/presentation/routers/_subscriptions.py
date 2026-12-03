"""Routers de subscriptions: cambios de plan y gestión de subscriptions de MercadoPago."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    GetCurrentUser,
    is_authenticated_current_user,
)
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.infrastructure.adapters.http.input.payment_schemas import (
    CreateSubscriptionSchema,
    PlanChangeSchema,
    UpdatePaymentMethodSchema,
)
from src.billing.infrastructure.adapters.http.output.payment_schemas import (
    PlanChangeResponseSchema,
    SubscriptionSchema,
)
from src.billing.infrastructure.presentation.dependencies.subscription_dependencies import (
    GetCancelSubscriptionCase,
    GetChangePlanCase,
    GetCreateSubscriptionCase,
    GetListSubscriptionsCase,
    GetSubscriptionDetailCase,
    GetUpdatePaymentMethodCase,
)
from src.common.infrastructure.presentation.middlewares.rate_limiter import rate_limit

subscription_router = APIRouter(
    prefix="/billing/subscriptions",
    tags=["Billing / Subscriptions"],
    responses={401: {}, 403: {}},
    dependencies=[is_authenticated_current_user],
)


@subscription_router.put(
    path="/plan",
    status_code=status.HTTP_200_OK,
    summary="Cambia el plan de la subscription",
    description="Cambia el plan de la subscription del tenant actual. "
    "Las mejoras a planes de pago devuelven una URL de checkout de MercadoPago. "
    "Las degradaciones al plan FREE se rechazan (FREE solo es el estado posterior al trial o a la cancelación).",
    response_model=PlanChangeResponseSchema,
)
@rate_limit("5/minute")
async def change_plan(
    request: Request,
    data: PlanChangeSchema,
    current_user: GetCurrentUser,
    change_plan_case: GetChangePlanCase,
):
    """Cambia el plan de la subscription del tenant del usuario autenticado."""
    assert current_user.tenant_id is not None
    subscription, checkout_url = await change_plan_case.execute(
        tenant_id=current_user.tenant_id,
        new_plan_type=data.plan_type,
    )
    return {
        "subscription": subscription,
        "checkout_url": checkout_url,
    }


# ── Endpoints de gestión de subscriptions ────────────────────────────────────


@subscription_router.post(
    path="",
    status_code=status.HTTP_200_OK,
    summary="Activa la subscription recurrente",
    description=(
        "Activa la subscription existente del tenant para el cobro automático recurrente de MercadoPago. "
        "Requiere un card_token_id de MercadoPago.js CardForm. "
        "La subscription debe existir previamente (trial o plan anterior)."
    ),
    response_model=SubscriptionSchema,
)
@rate_limit("5/minute")
async def create_subscription(
    request: Request,
    data: CreateSubscriptionSchema,
    current_user: GetCurrentUser,
    create_subscription_case: GetCreateSubscriptionCase,
):
    """Activa la subscription del tenant con el cobro recurrente de MP."""
    assert current_user.tenant_id is not None
    return await create_subscription_case.execute(
        tenant_id=current_user.tenant_id,
        plan_type=data.plan_type,
        card_token_id=data.card_token_id,
        payer_email=current_user.email,
    )


@subscription_router.get(
    path="",
    status_code=status.HTTP_200_OK,
    summary="Lista las subscriptions",
    description="Lista las subscriptions del tenant actual con un filtro de estado opcional.",
    response_model=list[SubscriptionSchema],
)
async def list_subscriptions(
    current_user: GetCurrentUser,
    list_subscriptions_case: GetListSubscriptionsCase,
    status_filter: SubscriptionStatus | None = Query(default=None, alias="status"),
):
    """Lista las subscriptions del tenant del usuario autenticado."""
    assert current_user.tenant_id is not None
    return await list_subscriptions_case.execute(
        tenant_id=current_user.tenant_id,
        status_filter=status_filter,
    )


@subscription_router.get(
    path="/{id}",
    status_code=status.HTTP_200_OK,
    summary="Obtiene una subscription por ID",
    description="Devuelve una subscription por ID con aislamiento por tenant.",
    response_model=SubscriptionSchema,
)
async def get_subscription(
    id: UUID,
    current_user: GetCurrentUser,
    get_subscription_case: GetSubscriptionDetailCase,
):
    """Obtiene una subscription por UUID con aislamiento por tenant."""
    assert current_user.tenant_id is not None
    return await get_subscription_case.execute(
        subscription_id=id,
        tenant_id=current_user.tenant_id,
    )


@subscription_router.post(
    path="/{id}/cancel",
    status_code=status.HTTP_200_OK,
    summary="Cancela la subscription",
    description="Cancela una subscription. Es idempotente: cancelar una subscription ya cancelada devuelve 200.",
    response_model=SubscriptionSchema,
)
@rate_limit("5/minute")
async def cancel_subscription(
    request: Request,
    id: UUID,
    current_user: GetCurrentUser,
    cancel_subscription_case: GetCancelSubscriptionCase,
):
    """Cancela una subscription por UUID."""
    assert current_user.tenant_id is not None
    return await cancel_subscription_case.execute(
        subscription_id=id,
        tenant_id=current_user.tenant_id,
    )


@subscription_router.post(
    path="/{id}/payment-method",
    status_code=status.HTTP_200_OK,
    summary="Actualiza el método de pago",
    description="Actualiza la tarjeta registrada de una subscription.",
    response_model=SubscriptionSchema,
)
@rate_limit("5/minute")
async def update_payment_method(
    request: Request,
    id: UUID,
    data: UpdatePaymentMethodSchema,
    current_user: GetCurrentUser,
    update_payment_method_case: GetUpdatePaymentMethodCase,
):
    """Actualiza el método de pago de una subscription por UUID."""
    assert current_user.tenant_id is not None
    return await update_payment_method_case.execute(
        subscription_id=id,
        tenant_id=current_user.tenant_id,
        card_token_id=data.card_token_id,
    )
