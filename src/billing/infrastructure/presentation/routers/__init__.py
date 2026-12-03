"""Routers de la capa de presentación de billing.

Agrupa los routers de webhooks, subscriptions y pagos en un único
``billing_routers`` que se registra en ``configure_routers``.
Cada router lleva su propio prefijo de ruta ``/billing`` y sus tags.
"""

from fastapi import APIRouter

from src.billing.infrastructure.presentation.routers._payments import payment_router as _payment_router
from src.billing.infrastructure.presentation.routers._subscriptions import subscription_router as _subscription_router
from src.billing.infrastructure.presentation.routers._webhooks import webhook_router as _webhook_router

billing_routers = APIRouter()
billing_routers.include_router(_webhook_router)
billing_routers.include_router(_subscription_router)
billing_routers.include_router(_payment_router)

__all__ = ["billing_routers"]
