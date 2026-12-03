from redis.asyncio import Redis

from src.auth.application.ports.token_blacklist_port import ITokenBlacklistService

KEY_PREFIX = "blacklist:"


class RedisTokenBlacklistService(ITokenBlacklistService):
    """Almacena en Redis los IDs de token revocados (jti) con un TTL igual a la
    validez restante del token.

    Redis expira las claves automáticamente cuando el token habría caducado
    de forma natural, manteniendo acotado el tamaño de la lista negra.
    """

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def blacklist(self, jti: str, ttl: int) -> None:
        key = f"{KEY_PREFIX}{jti}"
        await self.redis.set(key, "1", ex=ttl)

    async def is_blacklisted(self, jti: str) -> bool:
        key = f"{KEY_PREFIX}{jti}"
        result = await self.redis.exists(key)
        return result > 0
