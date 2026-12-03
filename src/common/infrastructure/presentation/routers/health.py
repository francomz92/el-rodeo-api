"""Endpoint de health check.

Proporciona un endpoint ``GET /health`` que verifica la conectividad con
PostgreSQL y Redis. Devuelve HTTP 200 cuando todos los servicios son accesibles
y HTTP 503 cuando alguno no lo es.
"""

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from src.common.infrastructure.adapters.correlation import get_correlation_id
from src.common.infrastructure.presentation.dependencies.redis import GetRedisClient
from src.common.utils import log

health_router = APIRouter()


class HealthResponse(BaseModel):
    """Esquema del cuerpo de la response de health check."""

    status: str  # "healthy" | "unhealthy"
    database: str  # "ok" | "unreachable"
    redis: str  # "ok" | "unreachable"


@health_router.get(
    "/health",
    response_model=HealthResponse,
    responses={
        200: {"description": "Todos los servicios operativos"},
        503: {"description": "Uno o más servicios no operativos", "model": HealthResponse},
    },
    summary="Verificación de estado",
    description="Devuelve el estado de conectividad de la base de datos y Redis.",
    tags=["observability"],
)
async def health_check(response: Response, redis_client: GetRedisClient) -> HealthResponse:
    """Verifica la conectividad con la base de datos y con Redis.

    Returns:
        200 con ``status: "healthy"``, ``database: "ok"``, ``redis: "ok"``
        cuando todos los servicios son accesibles.

        503 con ``status: "unhealthy"`` y estado ``"unreachable"`` por servicio
        cuando alguno está caído.
    """
    cid = get_correlation_id()

    # Imports diferidos — usa el engine/redis que tenga la app en el momento de la llamada
    from src.common.infrastructure.persistence.connections.db import engine

    # ── Comprueba la base de datos ───────────────────────────────────────
    db_status = "ok"
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        db_status = "unreachable"

    # ── Comprueba Redis ──────────────────────────────────────────────────
    redis_status = "ok"
    try:
        await redis_client.ping()  # type: ignore[misc]
    except Exception:
        redis_status = "unreachable"

    # ── Determina el estado general ──────────────────────────────────────
    all_healthy = db_status == "ok" and redis_status == "ok"
    overall = "healthy" if all_healthy else "unhealthy"

    # ── Establece el estado de la response ───────────────────────────────
    http_status = status.HTTP_200_OK if all_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    response.status_code = http_status

    log.info(
        "Health check: {status} (db={db}, redis={redis})",
        status=overall,
        db=db_status,
        redis=redis_status,
        correlation_id=cid,
    )

    return HealthResponse(status=overall, database=db_status, redis=redis_status)
