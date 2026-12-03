"""Cliente HTTP de MercadoPago que implementa IPaymentGateway.

Usa httpx.AsyncClient con autenticación Bearer, reintentos 5xx con backoff
exponencial y mapeo de errores a MercadoPagoError.

Se divide en http.py (request/reintentos), signature.py (validación de webhook)
y mappers.py (mapeo de estados) para facilitar el mantenimiento.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

import httpx

from src.billing.domain.constants.payments import PaymentStatus
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.exceptions import PaymentGatewayError
from src.billing.domain.repositories._payment_gateway_port import (
    AuthorizedPaymentResult,
    AutoRecurringData,
    BackUrlsData,
    IPaymentGateway,
    ItemData,
    PaymentResult,
    PreferenceResult,
    SubscriptionResult,
)
from src.billing.infrastructure.adapters.payment_gateway.http import request as _request
from src.billing.infrastructure.adapters.payment_gateway.mappers import (
    map_mp_status as _map_mp_status,
    map_mp_subscription_status as _map_mp_subscription_status,
    map_subscription_status_to_mp as _map_subscription_status_to_mp,
)
from src.billing.infrastructure.adapters.payment_gateway.signature import validate_signature as _validate_signature
from src.common.infrastructure.core import settings

__all__ = ["MercadoPagoHttpClient"]


class MercadoPagoHttpClient(IPaymentGateway):
    """Cliente HTTP de la API de MercadoPago.

    Provee la creación de preferencias, la consulta de pagos, los reembolsos y
    la validación de la firma de webhooks.
    """

    BASE_URL = "https://api.mercadopago.com"

    def __init__(self) -> None:
        access_token = settings.MP_ACCESS_TOKEN
        if not access_token:
            raise PaymentGatewayError(
                message="MP_ACCESS_TOKEN no está configurado",
                # Configuración local incorrecta: no hubo intercambio con el
                # upstream, así que no existe upstream_status: solo el centinela
                # de response.
                status_code=PaymentGatewayError.NO_RESPONSE_STATUS,
            )
        self._access_token = access_token
        self._webhook_secret = settings.MP_WEBHOOK_SECRET
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            timeout=30.0,
        )

    async def create_preference(
        self,
        items: list[ItemData],
        back_urls: BackUrlsData,
        notification_url: str,
        external_reference: str,
    ) -> PreferenceResult:
        """Crea una preferencia de MercadoPago Checkout Pro."""
        body: dict[str, Any] = {
            "items": [
                {
                    "title": item.title,
                    "quantity": item.quantity,
                    "unit_price": str(item.unit_price),
                    "currency_id": item.currency_id,
                }
                for item in items
            ],
            "back_urls": {
                "success": back_urls.success,
                "failure": back_urls.failure,
                "pending": back_urls.pending,
            },
            "notification_url": notification_url,
            "external_reference": external_reference,
        }
        data = await _request(
            self._client,
            method="POST",
            path="/checkout/preferences",
            json_body=body,
            idempotent=True,
        )
        return PreferenceResult(id=data["id"], init_point=data["init_point"])

    async def get_payment(self, payment_id: str) -> PaymentResult:
        """Obtiene el estado y los detalles de un pago de MercadoPago."""
        data = await _request(
            self._client,
            method="GET",
            path=f"/v1/payments/{payment_id}",
        )
        raw_status = data.get("status", "")
        txn_amount = data.get("transaction_amount")
        return PaymentResult(
            id=str(payment_id),
            status=_map_mp_status(raw_status),
            external_reference=data.get("external_reference"),
            transaction_amount=Decimal(str(txn_amount)) if txn_amount is not None else None,
            payment_method_id=data.get("payment_method", {}).get("id") if isinstance(data.get("payment_method"), dict) else None,
            payment_type_id=data.get("payment_type_id"),
            payer_email=data.get("payer", {}).get("email") if isinstance(data.get("payer"), dict) else None,
        )

    async def refund(self, payment_id: str, amount: Decimal | None = None) -> bool:
        """Reembolsa un pago de MercadoPago, de forma total o parcial."""
        body: dict[str, Any] = {}
        if amount is not None:
            body["amount"] = float(amount)

        data = await _request(
            self._client,
            method="POST",
            path=f"/v1/payments/{payment_id}/refunds",
            json_body=body or None,
        )
        return data.get("status") == "approved"

    def validate_signature(
        self,
        x_signature: str,
        x_request_id: str,
        data_id: str,
        secret: str,
    ) -> bool:
        """Valida la x-signature de un webhook IPN usando HMAC-SHA256."""
        return _validate_signature(x_signature, x_request_id, data_id, secret)

    # ── Métodos de SubscriptionEntity (Phase 0b) ─────────────────────────────────

    async def create_subscription(
        self,
        reason: str,
        auto_recurring: AutoRecurringData,
        payer_email: str,
        card_token_id: str,
        external_reference: str,
        back_url: str,
    ) -> SubscriptionResult:
        """Crea una subscription de MercadoPago con primer cobro inmediato."""
        body: dict[str, Any] = {
            "reason": reason,
            "auto_recurring": {
                "frequency": auto_recurring.frequency,
                "frequency_type": auto_recurring.frequency_type,
                "transaction_amount": auto_recurring.transaction_amount,
                "currency_id": auto_recurring.currency_id,
            },
            "payer_email": payer_email,
            "card_token_id": card_token_id,
            "external_reference": external_reference,
            "back_url": back_url,
            "status": "authorized",
        }
        data = await _request(
            self._client,
            method="POST",
            path="/preapproval",
            json_body=body,
            idempotent=True,
        )
        return self._parse_subscription_result(data)

    async def get_subscription(self, gateway_subscription_id: str) -> SubscriptionResult:
        """Obtiene el estado y los detalles de una subscription de MercadoPago."""
        data = await _request(
            self._client,
            method="GET",
            path=f"/preapproval/{gateway_subscription_id}",
        )
        return self._parse_subscription_result(data)

    async def cancel_subscription(self, gateway_subscription_id: str) -> None:
        """Cancela una subscription de MercadoPago."""
        await _request(
            self._client,
            method="PUT",
            path=f"/preapproval/{gateway_subscription_id}",
            # La grafía del gateway viene del mapper (dominio "canceled" ->
            # wire "cancelled"), así que el vocabulario vive en un solo lugar.
            json_body={"status": _map_subscription_status_to_mp(SubscriptionStatus.CANCELED)},
        )

    async def update_subscription(self, gateway_subscription_id: str, data: dict) -> SubscriptionResult:
        """Actualiza una subscription de MercadoPago (por ejemplo, cambia el método de pago)."""
        result = await _request(
            self._client,
            method="PUT",
            path=f"/preapproval/{gateway_subscription_id}",
            json_body=data,
        )
        return self._parse_subscription_result(result)

    async def get_authorized_payment(self, authorized_payment_id: str) -> AuthorizedPaymentResult:
        """Obtiene los detalles de una factura de pago autorizado de una subscription."""
        data = await _request(
            self._client,
            method="GET",
            path=f"/authorized_payments/{authorized_payment_id}",
        )
        txn_amount = data.get("transaction_amount")
        raw_status = data.get("status", "")
        try:
            payment_status: PaymentStatus | None = _map_mp_status(raw_status)
        except PaymentGatewayError:
            # Estado del gateway sin mapear: se conserva el string crudo y se deja
            # el estado de dominio sin asignar para que el caso registre un pago
            # no aprobado.
            payment_status = None
        return AuthorizedPaymentResult(
            id=str(data["id"]),
            status=raw_status,
            preapproval_id=str(data.get("preapproval_id", "")),
            payment_status=payment_status,
            transaction_amount=Decimal(str(txn_amount)) if txn_amount is not None else None,
            payment_id=data.get("payment_id") or data.get("payment", {}).get("id"),
            next_billing_date=self._parse_mp_datetime(data.get("next_billing_date")),
        )

    @staticmethod
    def _parse_subscription_result(data: dict) -> SubscriptionResult:
        """Convierte la response de /preapproval de MP en un SubscriptionResult."""
        raw_status = data.get("status", "")
        return SubscriptionResult(
            id=str(data["id"]),
            status=raw_status,
            subscription_status=_map_mp_subscription_status(raw_status),
            next_billing_date=MercadoPagoHttpClient._parse_mp_datetime(data.get("next_billing_date")),
            billing_date=MercadoPagoHttpClient._parse_mp_datetime(data.get("billing_date")),
            card_id=data.get("card_id"),
            payer_email=data.get("payer_email"),
        )

    @staticmethod
    def _parse_mp_datetime(value: str | None) -> datetime | None:
        """Parsea una cadena datetime ISO 8601 de MP o devuelve None."""
        if value is None:
            return None
        try:
            if isinstance(value, str):
                if value.endswith("Z"):
                    value = value[:-1] + "+00:00"
                return datetime.fromisoformat(value)
            return None
        except (ValueError, TypeError):
            return None

    async def close(self) -> None:
        """Cierra el cliente HTTP subyacente."""
        await self._client.aclose()
