"""Gestión del correlation ID mediante contextvars.

Proporciona propagación del correlation ID segura para asincronía usando
``contextvars.ContextVar`` de Python. Cada request recibe un ID único, ya sea
a partir de una cabecera ``X-Request-ID`` provista por el cliente o generado
automáticamente.
"""

import uuid
from contextvars import ContextVar, Token

correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="")


def get_correlation_id() -> str:
    """Devuelve el correlation ID actual, o ``""`` si no hay ninguno establecido."""
    return correlation_id_var.get()


def set_correlation_id(value: str | None = None) -> tuple[str, Token]:
    """Establece y devuelve un correlation ID para el contexto actual.

    Si *value* es ``None`` (por defecto) se genera una nueva cadena UUID en
    hexadecimal. En caso contrario *value* se almacena tal cual.
    """
    cid = value if value is not None else uuid.uuid4().hex
    token = correlation_id_var.set(cid)
    return cid, token


def reset_correlation_id(token: Token) -> None:
    """Restablece a ``""`` el correlation ID del contexto actual."""
    correlation_id_var.reset(token)


__all__ = ["correlation_id_var", "get_correlation_id", "set_correlation_id", "reset_correlation_id"]
