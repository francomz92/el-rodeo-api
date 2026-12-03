from enum import StrEnum


class PurchaseStatus(StrEnum):
    """Ciclo de vida de una compra: el stock se mueve solo después de la confirmación."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
