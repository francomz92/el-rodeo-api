from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.billing.infrastructure.adapters.payment_gateway.shared import (
    close_shared_mercadopago_client,
)
from src.common.domain.types import EnvironmentType
from src.common.infrastructure.adapters.http.output.errors import StandardErrorResponse
from src.common.infrastructure.adapters.websocket.subscriber import RedisPubSubSubscriber
from src.common.infrastructure.core import settings
from src.common.infrastructure.core.app import configure_app
from src.common.infrastructure.persistence.connections.db import engine
from src.common.infrastructure.persistence.connections.redis import _redis_client
from src.common.infrastructure.persistence.models.base import Model
from src.common.infrastructure.presentation.dependencies.websocket import _get_ws_manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Usa las migraciones de Alembic cuando están disponibles; en desarrollo cae a create_all
    if settings.ENVIRONMENT is EnvironmentType.DEVELOPMENT:
        async with engine.begin() as conn:
            has_migrations = await conn.run_sync(lambda sync_conn: sync_conn.dialect.has_table(sync_conn, "alembic_version"))
            if not has_migrations:
                await conn.run_sync(Model.metadata.create_all)

    # ── Subscriber de Pub/Sub de WebSocket ───────────────────────────────

    ws_manager = _get_ws_manager()
    ws_subscriber = RedisPubSubSubscriber(
        redis_client=_redis_client,
        manager=ws_manager,
    )
    await ws_subscriber.start()

    # Guarda el subscriber en el estado de la app para un eventual acceso desde el ciclo de vida
    app.state.ws_subscriber = ws_subscriber

    yield

    # ── Apagado ──────────────────────────────────────────────────────────
    await ws_subscriber.stop()
    await ws_manager.close_all()
    await close_shared_mercadopago_client()


app = FastAPI(
    version="0.1.0",
    lifespan=lifespan,
    **settings.EXTRA_APP_CONFIG,
    responses={
        422: {"model": StandardErrorResponse},
    },
)
configure_app(app)

# ── Métricas de Prometheus ──────────────────────────────────────────────────
# Debe configurarse DESPUÉS de la cadena de middleware para envolver toda la app.
if settings.PROMETHEUS_ENABLED:
    from prometheus_fastapi_instrumentator import Instrumentator

    instrumentator = Instrumentator().instrument(app)
    instrumentator.expose(app, endpoint="/metrics", include_in_schema=False)
