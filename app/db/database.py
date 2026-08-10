import os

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


class _PrismaSessionContext:
    async def __aenter__(self) -> Prisma:
        return await ensure_db_connected()

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        return False


class _PrismaSessionFactory:
    def __call__(self) -> _PrismaSessionContext:
        return _PrismaSessionContext()


AsyncSessionLocal = _PrismaSessionFactory()


async def get_db():
    db = await ensure_db_connected()
    yield db


async def init_db():
    """Ensure the database client is connected (schema is managed via `prisma migrate`)."""
    await ensure_db_connected()
