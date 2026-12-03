"""Funciones de utilidad de IP para el middleware.

Proporciona un helper para determinar la IP real del cliente detrás de proxies
inversos leyendo primero la cabecera ``X-Forwarded-For``.
"""

from fastapi import Request


def get_client_ip(request: Request) -> str:
    """Resuelve la IP del cliente que origina un request.

    Lee primero ``X-Forwarded-For`` (tomando la dirección más a la izquierda),
    después recurre a ``request.client.host`` y finalmente a la dirección de
    loopback ``127.0.0.1``.

    Args:
        request: La instancia de ``Request`` de FastAPI entrante.

    Returns:
        Una representación en cadena de la dirección IP del cliente.
    """
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    client = request.client
    return client[0] if client else "127.0.0.1"
