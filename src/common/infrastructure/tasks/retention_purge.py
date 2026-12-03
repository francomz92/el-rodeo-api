"""Purga de retención: DELETE por lotes de entradas antiguas de audit_log.

Uso:
    python -m src.common.infrastructure.tasks.retention_purge --days 180

Elimina las entradas más antiguas que *retention_days* en lotes de 1000 para
evitar bloqueos prolongados sobre la tabla audit_log.
"""

import argparse
import asyncio
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from src.common.infrastructure.core._config import settings
from src.common.utils.date_utils import get_current_datetime

_BATCH_SIZE = 1000


async def purge_old_audit_entries(
    retention_days: int = 180,
    connection: AsyncConnection | None = None,
    reference_date: datetime | None = None,
) -> int:
    """Elimina las entradas de audit_log más antiguas que el período de retención.

    Elimina en lotes de {_BATCH_SIZE} para evitar bloqueos prolongados.
    Cada lote es autocontenido — es seguro interrumpir y reanudar.

    Args:
        retention_days: Antigüedad en días a partir de la cual una entrada es elegible para DELETE.
        connection: Conexión async a la base de datos. Si es None, crea la propia (para uso por CLI).
        reference_date: Sustituye el "ahora" para tests deterministas. Por defecto, el UTC actual.

    Returns:
        Número de filas eliminadas.
    """
    now = reference_date or get_current_datetime()
    cutoff = now - timedelta(days=retention_days)
    total_deleted = 0

    stmt = text("DELETE FROM audit_log WHERE id IN (SELECT id FROM audit_log WHERE created_at < :cutoff LIMIT :batch_size)")

    async def _purge(conn: AsyncConnection) -> None:
        nonlocal total_deleted

        while True:
            result = await conn.execute(
                stmt,
                {"cutoff": cutoff, "batch_size": _BATCH_SIZE},
            )
            total_deleted += result.rowcount
            if result.rowcount < _BATCH_SIZE:
                break

    if connection is not None:
        await _purge(connection)
    else:
        engine = create_async_engine(settings.DB_URL)
        async with engine.begin() as conn:
            await _purge(conn)
        await engine.dispose()

    return total_deleted


# ── Punto de entrada de la CLI ─────────────────────────────────────────────────


def main() -> None:
    """Punto de entrada de la CLI para la purga de retención manual."""
    parser = argparse.ArgumentParser(
        description="Delete old audit_log entries from the database.",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=180,
        help="Retention period in days (default: 180)",
    )
    args = parser.parse_args()

    count = asyncio.run(purge_old_audit_entries(retention_days=args.days))
    print(f"Deleted {count} old audit_log entrie(s).")


if __name__ == "__main__":
    main()
