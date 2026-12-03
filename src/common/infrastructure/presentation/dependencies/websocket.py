"""Inyección de dependencias relacionada con WebSocket.

Proporciona la instancia singleton de ``ConnectionManager`` (con alcance de
aplicación, no de request) y las dependencias relacionadas.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from src.common.infrastructure.adapters.websocket.manager import ConnectionManager

_manager: ConnectionManager | None = None


def _get_ws_manager() -> ConnectionManager:
    """Devuelve la instancia singleton de ConnectionManager."""
    global _manager
    if _manager is None:
        _manager = ConnectionManager()
    return _manager


GetWsManager = Annotated[ConnectionManager, Depends(_get_ws_manager)]
