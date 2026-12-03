"""Mappers de las responses de la API de MercadoPago.

Se extrajeron de _client.py para reducir el tamaño del archivo. Son funciones
puras que transforman las responses de la API de MercadoPago en tipos de dominio.
"""

from src.billing.domain.constants.payments import PaymentStatus
from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.exceptions import PaymentGatewayError

__all__ = ["map_mp_status", "map_mp_subscription_status", "map_subscription_status_to_mp"]


def map_mp_status(mp_status: str) -> PaymentStatus:
    """Mapea el estado de pago de MercadoPago al enum PaymentStatus."""
    mapping = {
        "pending": PaymentStatus.PENDING,
        "approved": PaymentStatus.APPROVED,
        "rejected": PaymentStatus.REJECTED,
        "refunded": PaymentStatus.REFUNDED,
        "cancelled": PaymentStatus.CANCELED,
        "in_process": PaymentStatus.PENDING,
        "in_mediation": PaymentStatus.PENDING,
        "charged_back": PaymentStatus.CHARGED_BACK,
    }
    if mp_status not in mapping:
        raise PaymentGatewayError(f"Estado de pago de MercadoPago desconocido: {mp_status}")
    return mapping[mp_status]


def map_mp_subscription_status(mp_status: str) -> SubscriptionStatus | None:
    """Mapea el estado de suscripción de MercadoPago al enum SubscriptionStatus.

    ``"pending"`` no tiene ninguna autoridad sobre el estado local: el
    preapproval existe pero su primer cobro todavía no se cobró, y la
    subscription local puede legítimamente ser ACTIVE (cobrando) o TRIAL
    (alta reciente). Devolver ``None`` conserva el estado local
    (Fase 4 #4 — mapear ``pending`` a TRIAL permitía que una notificación de
    preapproval pendiente degradara una subscription ACTIVE).
    """
    mapping: dict[str, SubscriptionStatus | None] = {
        "authorized": SubscriptionStatus.ACTIVE,
        "cancelled": SubscriptionStatus.CANCELED,
        "paused": SubscriptionStatus.PAUSED,
        # MP "pending" = espera del primer cobro => se conserva el estado local.
        "pending": None,
    }
    if mp_status not in mapping:
        raise PaymentGatewayError(f"Estado de suscripción de MercadoPago desconocido: {mp_status}")
    return mapping[mp_status]


def map_subscription_status_to_mp(status: SubscriptionStatus) -> str:
    """Mapea un SubscriptionStatus de dominio a la grafía de preapproval de MercadoPago.

    Es la dirección inversa de :func:`map_mp_subscription_status` y el único
    punto de conversión entre los dos vocabularios: el gateway escribe el
    estado de cancelación como ``"cancelled"`` (doble l) mientras que el valor
    del enum de dominio es ``"canceled"``. Solo se mapean los estados que
    realmente se envían al gateway; cualquier otro no tiene grafía en
    MercadoPago y lanza una excepción.
    """
    mapping = {
        SubscriptionStatus.ACTIVE: "authorized",
        SubscriptionStatus.CANCELED: "cancelled",
        SubscriptionStatus.PAUSED: "paused",
        SubscriptionStatus.TRIAL: "pending",
    }
    if status not in mapping:
        raise PaymentGatewayError(f"El estado de suscripción {status.value} no tiene equivalente en MercadoPago")
    return mapping[status]
