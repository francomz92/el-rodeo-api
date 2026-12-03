"""Endpoint WebSocket de notificaciones.

Proporciona un endpoint WebSocket ``/ws/notifications`` que valida tokens JWT y
gestiona las conexiones por tenant mediante ``ConnectionManager``.
"""

from __future__ import annotations

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from src.common.infrastructure.presentation.dependencies.websocket import (
    GetWsManager,
)

router = APIRouter(tags=["WebSocket"])


@router.websocket("/ws/notifications")
async def websocket_notifications(
    websocket: WebSocket,
    manager: GetWsManager,
    token: str = Query(...),
) -> None:
    """Acepta una conexión WebSocket para notificaciones en tiempo real.

    Valida un token de corta duración específico de WS (no el access token REST).
    Cierra con el código 4001 si el token es inválido, expiró o falta.
    """
    try:
        from src.common.infrastructure.adapters.security.tokens import TokenService
        from src.common.infrastructure.core import settings

        token_service = TokenService(
            secret=settings.SECRET,
            algorithm=settings.JWT_ALGORITHM,
        )
        payload = token_service.decode(token)

        # Debe ser un token específico de WS
        if payload.get("type") != "ws" or payload.get("purpose") != "websocket":
            await websocket.close(code=4001)
            return

        tenant_id_str = payload.get("tenant_id")
        if tenant_id_str is None:
            await websocket.close(code=4001)
            return
        tenant_id = str(tenant_id_str)
    except Exception:
        await websocket.close(code=4001)
        return

    try:
        await manager.connect(tenant_id, websocket)
    except Exception:
        await websocket.close(code=4001)
        return
    try:
        while True:
            # Mantiene la conexión viva esperando mensajes
            # (en esta versión no se procesan los mensajes del cliente)
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        manager.disconnect(tenant_id, websocket)
