"""Shared MercadoPago client lifecycle (Fase 4 #3, L14).

One httpx.AsyncClient per process instead of one leak per request or
worker run; ``close_shared_mercadopago_client`` closes and resets it.
"""


from unittest.mock import AsyncMock

import pytest

import src.billing.infrastructure.adapters.payment_gateway.shared as shared_mod
from src.billing.infrastructure.adapters.payment_gateway.shared import (
    close_shared_mercadopago_client,
    get_shared_mercadopago_client,
)

pytestmark = [pytest.mark.asyncio]


async def test_shared_client_is_a_singleton() -> None:
    first = get_shared_mercadopago_client()
    second = get_shared_mercadopago_client()
    assert first is second


async def test_close_resets_the_singleton() -> None:
    first = get_shared_mercadopago_client()
    recorder = AsyncMock()
    first.close = recorder
    await close_shared_mercadopago_client()
    recorder.assert_awaited_once()
    assert shared_mod._shared is None
