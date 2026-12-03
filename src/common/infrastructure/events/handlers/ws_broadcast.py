"""Handler del EventBus que publica los eventos de dominio en Redis Pub/Sub
para la entrega por WebSocket entre instancias.
"""

from __future__ import annotations

import json

from src.common.domain.events.base import DomainEvent
from src.common.utils import log


class WebSocketBroadcastHandler:
    """Handler del EventBus que publica los eventos de dominio en Redis Pub/Sub
    para la entrega por WebSocket entre instancias.

    El subscriber de Redis Pub/Sub de cada instancia de la aplicación recoge
    estos mensajes y los retransmite a las conexiones WebSocket locales.
    """

    def __init__(self, redis_client) -> None:
        self._redis = redis_client

    async def __call__(self, event: DomainEvent) -> None:
        """Publica *event* en Redis Pub/Sub para la entrega por WebSocket."""
        # Extrae el tenant_id de los metadatos del evento
        metadata = event.metadata or {}
        tenant_id = metadata.get("tenant_id")
        if tenant_id is None:
            log.debug("No tenant_id in event metadata — skipping WS broadcast")
            return

        message = {
            "event_id": str(event.event_id),
            "event_type": event.event_type,
            "aggregate_id": str(event.aggregate_id),
            "timestamp": event.timestamp.isoformat(),
        }

        channel = f"notifications:{tenant_id}"
        await self._publish(channel, message)

    async def _publish(self, channel: str, message: dict) -> None:
        """Publica *message* en el *channel* de Redis."""
        try:
            await self._redis.publish(
                channel,
                json.dumps(message, default=str),
            )
        except Exception as e:
            log.error("Failed to publish to {}: {}", channel, e)
