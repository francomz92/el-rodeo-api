"""Despachador de webhooks con firma HMAC-SHA256 y backoff exponencial."""

import asyncio
import hashlib
import hmac
import json
from typing import Any

from httpx import AsyncClient, HTTPError

from src.common.utils import log


class WebhookDispatcher:
    """Despacha los eventos de dominio a los subscribers de webhook de cada tenant.

    Firma el payload con HMAC-SHA256 usando el secreto del subscriber, hace el
    POST a la URL del subscriber e implementa un backoff exponencial
    (1s, 2s, 4s, 8s — 4 esperas entre 5 intentos, hasta 15s en total).
    """

    MAX_RETRIES = 5

    def __init__(self, client: AsyncClient | None = None) -> None:
        self._client = client or AsyncClient(timeout=10.0)

    async def dispatch(
        self,
        url: str,
        secret: str,
        payload: dict[str, Any],
        event_id: str = "",
    ) -> bool:
        """Hace POST de *payload* a *url* firmado con HMAC-SHA256 usando *secret*.

        Reintenta hasta MAX_RETRIES con backoff exponencial (1, 2, 4, 8s).
        Devuelve True si tiene éxito y False cuando fallan todos los reintentos.
        """
        body = json.dumps(payload, default=str)
        signature = hmac.new(
            secret.encode(),
            body.encode(),
            hashlib.sha256,
        ).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "X-Webhook-Signature": f"sha256={signature}",
        }
        if event_id:
            headers["X-Event-Id"] = event_id

        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                resp = await self._client.post(url, content=body, headers=headers)
                if resp.is_success:
                    return True
                log.warning("Webhook {} attempt {}: HTTP {}", url, attempt, resp.status_code)
            except HTTPError as e:
                log.warning("Webhook {} attempt {} failed: {}", url, attempt, e)

            if attempt < self.MAX_RETRIES:
                await asyncio.sleep(2 ** (attempt - 1))  # 1, 2, 4, 8s

        log.error("Webhook {} failed after {} attempts", url, self.MAX_RETRIES)
        return False
