from typing import Annotated, AsyncGenerator

from fastapi import Depends

from src.auth.application.ports.token_blacklist_port import ITokenBlacklistService
from src.common.infrastructure.adapters.security.token_blacklist import (
    RedisTokenBlacklistService,
)
from src.common.infrastructure.persistence.connections.redis import Redis, _redis_client


async def _get_redis_client() -> AsyncGenerator[Redis, None]:
    """Devuelve la conexión compartida de Redis.

    Usa un singleton a nivel de módulo para evitar crear una nueva conexión TCP
    (y un pool de conexiones) por request. El pool lo gestiona redis-py de forma
    interna: las conexiones se toman y se devuelven de manera transparente.
    """
    yield _redis_client


def _get_blacklist_service(
    redis: Annotated[Redis, Depends(_get_redis_client)],
) -> ITokenBlacklistService:
    return RedisTokenBlacklistService(redis)


GetRedisClient = Annotated[Redis, Depends(_get_redis_client)]
GetTokenBlacklistService = Annotated[
    ITokenBlacklistService,
    Depends(_get_blacklist_service),
]
