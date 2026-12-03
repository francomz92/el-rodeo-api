"""Router de webhooks para las notificaciones IPN de MercadoPago.

Este router es PÚBLICO: no tiene dependencia de autenticación. MercadoPago exige
una response 200 OK para los requests IPN aceptados; los requests con una
``x-signature`` inválida se rechazan con 401.

La validación de la firma FALLA ABIERTA cuando ``MP_WEBHOOK_SECRET`` está vacío: el
``HandleIpnCase.validate_signature`` compartido acepta cualquier firma cuando no hay
secreto configurado, así que un despliegue sin configurar acepta webhooks sin
verificar. Documentado según F2-5 map #19 (odd/tasks/billing-refactor.md); el
comportamiento en runtime no cambia en esta fase.
"""

import asyncio

from fastapi import APIRouter, Header, Query, Request, Response, status

from src.billing.domain.exceptions import PaymentGatewayError
from src.billing.infrastructure.presentation.dependencies.webhook_dependencies import (
    GetHandleIpnCase,
)
from src.common.infrastructure.presentation.middlewares.rate_limiter import rate_limit
from src.common.utils import log

webhook_router = APIRouter(
    prefix="/billing/webhooks",
    tags=["Billing / Webhooks"],
    responses={401: {}},
)


@webhook_router.post(
    path="/mercadopago",
    status_code=status.HTTP_200_OK,
    summary="Recibe el webhook IPN de MercadoPago",
    description=(
        "Endpoint público para las notificaciones IPN de MercadoPago. "
        "Devuelve 200 OK para los eventos aceptados (firma válida) y 401 cuando la x-signature no es válida. "
        "El procesamiento se ejecuta en una tarea en segundo plano."
    ),
)
@rate_limit("20/minute")
async def mercadopago_webhook(
    request: Request,
    handle_ipn_case: GetHandleIpnCase,
    topic: str = Query(..., description="Tópico de la notificación (payment, merchant_order)"),
    id: str = Query(..., description="ID del recurso"),
    x_signature: str = Header(..., alias="x-signature"),
    x_request_id: str = Header(..., alias="x-request-id"),
) -> Response:
    """Atiende las notificaciones IPN de MercadoPago.

    Valida la x-signature de forma sincrónica antes de lanzar la tarea en segundo
    plano, para que los requests falsificados se rechacen de inmediato (antes de
    cualquier procesamiento async). Devuelve 200 OK para los requests aceptados
    (401 con una firma inválida); el procesamiento se difiere para no bloquear el
    timeout de 22 segundos de MP.

    Falla abierta (F2-5 map #19): cuando ``MP_WEBHOOK_SECRET`` está vacío, la
    verificación de la firma se omite por completo y todo request se acepta con
    200: hay que configurar el secreto para aplicar la validación.
    """
    # Se valida la firma de forma sincrónica antes del procesamiento en segundo plano
    if not handle_ipn_case.validate_signature(
        x_signature=x_signature,
        x_request_id=x_request_id,
        data_id=id,
    ):
        raise PaymentGatewayError(
            message="Firma x-signature del webhook no válida",
            status_code=401,
        )

    task = asyncio.create_task(
        handle_ipn_case.execute(
            topic=topic,
            id=id,
            x_signature=x_signature,
            x_request_id=x_request_id,
        )
    )

    def _log_task_error(t: asyncio.Task) -> None:
        if t.cancelled():
            return
        exc = t.exception()
        if exc:
            log.error("Webhook IPN task failed", exc_info=exc)

    task.add_done_callback(_log_task_error)
    return Response(status_code=200)
