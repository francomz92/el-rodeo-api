"""Configuración del logger Loguru con salida estructurada en JSON/texto.

Proporciona ``configure_logger()`` (cacheada) que configura:

- Sink de stdout en el nivel ``LOG_LEVEL``, con formato determinado por ``LOG_FORMAT``
- ``{project_root}/logs/error.log`` — ERROR+, rotación de 10 MB, retención de 30 días
- ``{project_root}/logs/app_{date}.log`` — INFO+, rotación de 10 MB, retención de 30 días (solo no-DEBUG)

La función ``correlation_filter`` inyecta el correlation ID activo
en el dict ``extra`` de cada registro de log antes de formatearlo.
"""

import json
import sys
from datetime import datetime
from functools import lru_cache
from typing import Any, cast

from loguru import logger
from loguru._logger import Logger

from src.common.infrastructure.adapters.correlation import get_correlation_id
from src.common.infrastructure.core import settings

# ── Plantilla de formato de texto ─────────────────────────────────────────────

_TEXT_FORMAT = "{time:%d-%m-%Y %H:%M:%S} | {level:8} | {name}:{function}:{line} - {message}"


# ── Filtro de correlation ─────────────────────────────────────────────────────


def correlation_filter(record: object) -> bool:
    """Filtro de Loguru: inyecta el correlation_id actual en el ``extra`` de *record*.

    Siempre devuelve ``True`` (nunca descarta registros).
    """
    log_record = cast(dict[str, Any], record)
    cid = get_correlation_id()
    if cid:
        log_record["extra"]["correlation_id"] = cid
    return True


# ── Helpers de formato ────────────────────────────────────────────────────────


def _make_json_record(record: dict) -> dict:
    """Convierte el dict de un registro de Loguru en un diccionario seguro para JSON."""
    timestamp = record["time"]
    if isinstance(timestamp, datetime):
        timestamp = timestamp.isoformat()
    else:
        timestamp = str(timestamp)

    return {
        "timestamp": timestamp,
        "level": record["level"].name,
        "name": record["name"],
        "function": record["function"],
        "line": record["line"],
        "message": record["message"],
        "correlation_id": record["extra"].get("correlation_id", ""),
    }


def _json_format(record: object) -> str:
    """Formato invocable para la salida de log en JSON.

    Devuelve una plantilla de formato que Loguru puede procesar mediante
    ``format_map``. Las llaves del JSON se escapan para que pasen de forma
    literal, mientras que el marcador ``{exception}`` se conserva para que
    Loguru lo resuelva. Los signos de menor y mayor del JSON se escapan para
    evitar que el parser de etiquetas de color de Loguru lance ``ValueError``.
    """
    d = _make_json_record(cast(dict[str, Any], record))
    raw = json.dumps(d, default=str)
    # Escapa las llaves estructurales del JSON para que format_map las trate de forma literal
    escaped = raw.replace("{", "{{").replace("}", "}}")
    # Escapa los signos de menor y mayor para el Colorizer de Loguru.
    # Se usa el escape unicode de JSON \u003C (U+003C = '<') para que la salida
    # final siga siendo JSON válido una vez que format_map lo resuelve.
    escaped = escaped.replace("<", "\\u003C")
    # Añade el marcador de excepción (Loguru lo resuelve mediante format_map)
    return f"{escaped}\n{{exception}}"


# ── API pública ───────────────────────────────────────────────────────────────


@lru_cache
def configure_logger() -> Logger:
    """Configura los sinks de Loguru.

    Se llama una sola vez al arrancar la aplicación. Las llamadas
    posteriores no hacen nada gracias a ``@lru_cache``.
    """
    logger.remove()

    is_json = settings.LOG_FORMAT == "json"

    # --- Sink de stdout ----------------------------------------------------
    logger.add(
        sys.stdout,
        level=settings.LOG_LEVEL,
        format=_json_format if is_json else _TEXT_FORMAT,  # type: ignore[arg-type]
        filter=correlation_filter,  # type: ignore[arg-type]
        colorize=not is_json,
        enqueue=True,
        diagnose=settings.DEBUG,
    )  # ty:ignore[no-matching-overload]

    # --- Sink de archivo de errores ----------------------------------------
    logger.add(  # type: ignore[call-overload]
        settings.LOG_DIR / "error.log",
        level="ERROR",
        format=_json_format if is_json else _TEXT_FORMAT,  # ty:ignore[invalid-argument-type]
        filter=correlation_filter,  # ty:ignore[invalid-argument-type]
        rotation="10 MB",
        retention="30 days",
        enqueue=True,
        backtrace=settings.DEBUG,
        diagnose=settings.DEBUG,
    )

    # --- Sink de archivo de la aplicación (solo no-DEBUG) ------------------
    if not settings.DEBUG:
        logger.add(  # type: ignore[call-overload]
            settings.LOG_DIR / "app_{time:YYYY-MM-DD}.log",
            level="INFO",
            format=_json_format if is_json else _TEXT_FORMAT,  # ty:ignore[invalid-argument-type]
            filter=correlation_filter,  # ty:ignore[invalid-argument-type]
            rotation="10 MB",
            retention="30 days",
            enqueue=True,
            backtrace=settings.DEBUG,
            diagnose=settings.DEBUG,
        )

    return logger  # type: ignore
