"""Gestor de conexiones WebSocket por tenant.

Mantiene un mapeo en memoria de tenant_id → conjunto de conexiones WebSocket
activas para la entrega de notificaciones en tiempo real.
"""

from __future__ import annotations

import json

from fastapi import WebSocket

from src.common.utils import log


class ConnectionManager:
    """Gestiona las conexiones WebSocket por tenant.

    Mantiene un mapeo en memoria de tenant_id → conjunto de conexiones WebSocket
    activas. Lo usan tanto el endpoint de WebSocket (connect/disconnect) como el
    subscriber de Redis Pub/Sub (broadcast).
    """

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = {}

    async def connect(self, tenant_id: str, websocket: WebSocket) -> None:
        """Acepta y registra un WebSocket para *tenant_id*."""
        await websocket.accept()
        if tenant_id not in self._connections:
            self._connections[tenant_id] = set()
        self._connections[tenant_id].add(websocket)
        log.info(
            "WebSocket connected: tenant={} total={}",
            tenant_id,
            self._total(),
        )

    def disconnect(self, tenant_id: str, websocket: WebSocket) -> None:
        """Quita *websocket* del conjunto de conexiones de *tenant_id*."""
        if tenant_id in self._connections:
            self._connections[tenant_id].discard(websocket)
            if not self._connections[tenant_id]:
                del self._connections[tenant_id]
        log.info(
            "WebSocket disconnected: tenant={} total={}",
            tenant_id,
            self._total(),
        )

    async def broadcast(self, tenant_id: str, message: dict) -> None:
        """Envía *message* (serializado como JSON) a todas las conexiones de *tenant_id*.

        Las conexiones obsoletas (cuyo envío falló) se eliminan automáticamente.
        """
        if tenant_id not in self._connections:
            return
        stale: set[WebSocket] = set()
        payload = json.dumps(message, default=str)
        for ws in list(self._connections[tenant_id]):
            try:
                await ws.send_text(payload)
            except Exception:
                stale.add(ws)
        connections = self._connections.get(tenant_id)
        if connections is not None:
            for ws in stale:
                connections.discard(ws)
            if not connections:
                del self._connections[tenant_id]

    def get_connections(self, tenant_id: str) -> set[WebSocket]:
        """Devuelve el conjunto de conexiones activas de *tenant_id* (puede estar vacío)."""
        return self._connections.get(tenant_id, set())

    async def close_all(self) -> None:
        """Cierra todas las conexiones (se usa durante el apagado)."""
        for tenant_id, conns in list(self._connections.items()):
            for ws in list(conns):
                try:
                    await ws.close(code=1001, reason="Server shutting down")
                except Exception:
                    pass
            del self._connections[tenant_id]

    def _total(self) -> int:
        return sum(len(conns) for conns in self._connections.values())
