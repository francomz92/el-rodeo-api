"""Codificación y decodificación de tokens de cursor opacos para la paginación de la aplicación."""

import base64
import json
from uuid import UUID

from src.common.domain.exceptions import BusinessValidationError


class InvalidCursorError(BusinessValidationError):
    """Se lanza cuando un token de cursor está mal formado (se corresponde con HTTP 422)."""


def encode_cursor(id: str, sort_value: str | None = None) -> str:
    """Codifica un token de cursor opaco.

    El token es un diccionario JSON codificado en Base64 con alfabeto URL-safe
    que contiene las claves ``id`` y ``sort_value``. Cuando se omite
    ``sort_value``, se usa el id para ambas (ordenamiento por una sola columna,
    el id).
    """
    payload = json.dumps(
        {"id": str(id), "sort_value": str(sort_value) if sort_value is not None else str(id)},
        separators=(",", ":"),
    )
    return base64.urlsafe_b64encode(payload.encode()).decode()


def decode_cursor(cursor: str) -> dict[str, str]:
    """Decodifica un token de cursor de vuelta a ``{id, sort_value}``.

    Devuelve un diccionario con las claves ``id`` y ``sort_value`` (ambas cadenas).
    Lanza ``InvalidCursorError`` (HTTP 422) si el token está mal formado.
    """
    try:
        payload = base64.urlsafe_b64decode(cursor.encode()).decode()
        data = json.loads(payload)
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise InvalidCursorError("Token de cursor no válido") from exc

    if not isinstance(data, dict):
        raise InvalidCursorError("Token de cursor no válido")

    id_value = data.get("id")
    sort_value = data.get("sort_value")
    if not isinstance(id_value, str) or not isinstance(sort_value, str):
        raise InvalidCursorError("Token de cursor no válido")

    return {"id": id_value, "sort_value": sort_value}


def cursor_uuid(cursor_data: dict[str, str]) -> UUID:
    """Devuelve el campo ``id`` de un cursor decodificado como ``UUID``.

    Único helper para los puntos de llamada: evita que los ids mal formados se
    conviertan en errores 500 por ``ValueError`` no controlados. Lanza
    ``InvalidCursorError`` (HTTP 422).
    """
    try:
        return UUID(cursor_data["id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidCursorError("Token de cursor no válido") from exc
