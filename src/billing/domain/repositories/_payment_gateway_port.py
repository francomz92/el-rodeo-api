from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from src.billing.domain.constants.payments import PaymentStatus
from src.billing.domain.constants.subscriptions import SubscriptionStatus


@dataclass(frozen=True)
class ItemData:
    title: str
    quantity: int
    unit_price: Decimal
    currency_id: str = "ARS"


@dataclass(frozen=True)
class BackUrlsData:
    """URLs de redirección posterior al pago."""

    success: str
    failure: str
    pending: str


@dataclass(frozen=True)
class AutoRecurringData:
    """Configuración del cobro recurrente automático."""

    frequency: int
    frequency_type: str
    transaction_amount: float
    currency_id: str = "ARS"


@dataclass(frozen=True)
class PreferenceResult:
    id: str
    init_point: str


@dataclass(frozen=True)
class PaymentResult:
    """Resultado enriquecido de get_payment, con los detalles de la response de la pasarela."""

    id: str
    status: PaymentStatus
    external_reference: str | None = None
    transaction_amount: Decimal | None = None
    payment_method_id: str | None = None
    payment_type_id: str | None = None
    payer_email: str | None = None


@dataclass(frozen=True)
class SubscriptionResult:
    """Resultado de la API de suscripciones de la pasarela (/preapproval).

    ``subscription_status`` es el ``status`` de la pasarela ya mapeado a la
    constante de dominio; lo completa el adapter de la pasarela para que la
    capa de aplicación nunca importe mappers de infraestructura.
    """

    id: str
    status: str
    subscription_status: SubscriptionStatus | None = None
    next_billing_date: datetime | None = None
    billing_date: datetime | None = None
    card_id: str | None = None
    payer_email: str | None = None


@dataclass(frozen=True)
class AuthorizedPaymentResult:
    """Resultado de la API de pagos autorizados de la pasarela.

    ``payment_status`` es el ``status`` de la pasarela ya mapeado a la
    constante de dominio, completado por el adapter de la pasarela para que la
    capa de aplicación nunca importe mappers de infraestructura (mismo patrón
    que ``SubscriptionResult.subscription_status``). Es ``None`` cuando la
    pasarela informa un estado que el mapper no conoce.
    """

    id: str
    status: str
    preapproval_id: str
    payment_status: PaymentStatus | None = None
    transaction_amount: Decimal | None = None
    payment_id: str | None = None
    next_billing_date: datetime | None = None


class IPaymentGateway(ABC):
    @abstractmethod
    async def create_preference(
        self,
        items: list[ItemData],
        back_urls: BackUrlsData,
        notification_url: str,
        external_reference: str,
    ) -> PreferenceResult:
        """Crea una preferencia de Checkout Pro.

        Args:
            items: Lista de elementos a incluir en la preferencia.
            back_urls: URLs de redirección para éxito/fallo/pendiente.
            notification_url: URL del webhook para las notificaciones IPN.
            external_reference: Cadena de referencia del tenant.

        Returns:
            PreferenceResult con el ID de la preferencia y la URL de checkout.

        Raises:
            PaymentGatewayError: Si la API de la pasarela devuelve un error.
        """
        raise NotImplementedError

    @abstractmethod
    async def get_payment(self, payment_id: str) -> PaymentResult:
        """Obtiene el estado y los detalles de un pago de la pasarela.

        Args:
            payment_id: El ID del pago en la pasarela.

        Returns:
            PaymentResult con el estado, external_reference, el monto, etc.

        Raises:
            PaymentGatewayError: Si la API de la pasarela devuelve un error.
        """
        raise NotImplementedError

    @abstractmethod
    async def refund(self, payment_id: str, amount: Decimal | None = None) -> bool:
        """Reembolsa un pago de la pasarela, de forma total o parcial.

        Args:
            payment_id: El ID del pago en la pasarela.
            amount: Monto a reembolsar (None para el reembolso total).

        Returns:
            True si el reembolso fue exitoso.

        Raises:
            PaymentGatewayError: Si la API de la pasarela devuelve un error.
        """
        raise NotImplementedError

    @abstractmethod
    def validate_signature(
        self,
        x_signature: str,
        x_request_id: str,
        data_id: str,
        secret: str,
    ) -> bool:
        """Valida la x-signature de un webhook IPN mediante HMAC-SHA256.

        Args:
            x_signature: El valor del header x-signature (ts=...|v1=...).
            x_request_id: El valor del header x-request-id.
            data_id: El valor del parámetro de query data.id.
            secret: La clave secreta del webhook.

        Returns:
            True si la firma es válida.
        """
        raise NotImplementedError

    # ── Métodos de SubscriptionEntity (Fase 0b) ──────────────────────────────────

    @abstractmethod
    async def create_subscription(
        self,
        reason: str,
        auto_recurring: AutoRecurringData,
        payer_email: str,
        card_token_id: str,
        external_reference: str,
        back_url: str,
    ) -> SubscriptionResult:
        """Crea una suscripción en la pasarela con cobro recurrente automático.

        Args:
            reason: Descripción/etiqueta de la suscripción.
            auto_recurring: AutoRecurringData con frequency, frequency_type, transaction_amount, currency_id.
            payer_email: Email del pagador.
            card_token_id: Token de tarjeta proveniente del CardForm de gateway.js.
            external_reference: Cadena de referencia del tenant.
            back_url: URL de redirección posterior a la creación de la suscripción.

        Returns:
            SubscriptionResult con los detalles de la suscripción en la pasarela.

        Raises:
            PaymentGatewayError: Si la API de la pasarela devuelve un error.
        """
        raise NotImplementedError

    @abstractmethod
    async def get_subscription(self, gateway_subscription_id: str) -> SubscriptionResult:
        """Obtiene el estado y los detalles de una suscripción de la pasarela.

        Args:
            gateway_subscription_id: El ID de la suscripción en la pasarela.

        Returns:
            SubscriptionResult con el estado actual de la suscripción.

        Raises:
            PaymentGatewayError: Si la API de la pasarela devuelve un error.
        """
        raise NotImplementedError

    @abstractmethod
    async def cancel_subscription(self, gateway_subscription_id: str) -> None:
        """Cancela una suscripción de la pasarela.

        Args:
            gateway_subscription_id: El ID de la suscripción a cancelar en la pasarela.

        Raises:
            PaymentGatewayError: Si la API de la pasarela devuelve un error.
        """
        raise NotImplementedError

    @abstractmethod
    async def update_subscription(self, gateway_subscription_id: str, data: dict) -> SubscriptionResult:
        """Actualiza una suscripción de la pasarela (por ejemplo, el método de pago).

        Args:
            gateway_subscription_id: El ID de la suscripción en la pasarela.
            data: Diccionario de campos a actualizar (por ejemplo, card_token_id, status).

        Returns:
            SubscriptionResult con el estado actualizado de la suscripción.

        Raises:
            PaymentGatewayError: Si la API de la pasarela devuelve un error.
        """
        raise NotImplementedError

    @abstractmethod
    async def get_authorized_payment(self, authorized_payment_id: str) -> AuthorizedPaymentResult:
        """Obtiene los detalles de una factura de pago autorizado de una suscripción.

        Args:
            authorized_payment_id: El ID del pago autorizado en la pasarela.

        Returns:
            AuthorizedPaymentResult con los detalles del pago.

        Raises:
            PaymentGatewayError: Si la API de la pasarela devuelve un error.
        """
        raise NotImplementedError
