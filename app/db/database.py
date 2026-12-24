import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from prisma import Prisma

from app.config import config

os.environ.setdefault(
    "PRISMA_DATABASE_URL",
    config.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://", 1),
)

prisma = Prisma()


async def ensure_db_connected() -> Prisma:
    if not prisma.is_connected():
        await prisma.connect()
    return prisma


async def disconnect_db() -> None:
    if prisma.is_connected():
        await prisma.disconnect()


@asynccontextmanager
async def database_session() -> AsyncIterator[Prisma]:
    yield await ensure_db_connected()
