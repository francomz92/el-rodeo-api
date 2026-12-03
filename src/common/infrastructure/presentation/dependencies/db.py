from typing import Annotated, AsyncGenerator

from fastapi import Depends

from src.common.infrastructure.persistence.connections.db import (
    AsyncSession,
    AsyncSessionMaker,
)


async def _get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependencia que proporciona una sesión de base de datos."""
    db = AsyncSessionMaker()
    try:
        yield db
    finally:
        await db.close()


GetSession = Annotated[AsyncSession, Depends(_get_db)]
