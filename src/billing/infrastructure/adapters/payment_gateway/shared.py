"""Ciclo de vida compartido del cliente HTTP de MercadoPago.

Un solo ``httpx.AsyncClient`` por proceso en lugar de una fuga por request o por
ejecución del worker (Fase 4 #3, odd/tasks/billing-refactor.md L14). El lifespan
de FastAPI lo cierra al apagar la aplicación; los workers lo siguen reutilizando
entre ejecuciones.
"""

from __future__ import annotations

from src.billing.infrastructure.adapters.payment_gateway.client import (
    MercadoPagoHttpClient,
)

_shared: MercadoPagoHttpClient | None = None


def get_shared_mercadopago_client() -> MercadoPagoHttpClient:
    """Devuelve el cliente compartido del proceso y lo crea en el primer uso."""
    global _shared
    if _shared is None:
        _shared = MercadoPagoHttpClient()
    return _shared


async def close_shared_mercadopago_client() -> None:
    """Cierra el cliente compartido y reinicia el singleton (apagado de la app)."""
    global _shared
    if _shared is not None:
        await _shared.close()
        _shared = None
