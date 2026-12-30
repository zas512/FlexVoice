import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prisma.errors import PrismaError

from app.api.admin.evaluations import router as eval_router
from app.api.admin.router import router as admin_router
from app.api.health import router as health_router
from app.api.voice import router as voice_router
from app.auth import ensure_admin_user
from app.config import config
from app.db.database import disconnect_db, ensure_db_connected
from app.evaluations.worker import worker
from app.middleware import LoggingMiddleware, MetricsMiddleware
from app.monitoring.logging_config import logger
from app.monitoring.metrics import setup_metrics
from app.services.redis_service import redis_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    logger.info("Starting FlexVoice Voice Agent...")
    if not config.TWILIO_AUTH_TOKEN and not config.unsigned_local_calls():
        raise RuntimeError(
            "Set TWILIO_AUTH_TOKEN or explicitly enable local call simulation in development."
        )
    await ensure_db_connected()
    await redis_service.connect()
    try:
        await ensure_admin_user()
    except PrismaError, ValueError:  # DB may be mid-migration on first boot
        logger.exception("Could not ensure admin user")

    logger.info("FlexVoice started successfully!")
    evaluator = asyncio.create_task(worker())
    try:
        yield
    finally:
        evaluator.cancel()
        with suppress(asyncio.CancelledError):
            await evaluator
        await redis_service.disconnect()
        await disconnect_db()


app = FastAPI(
    title="FlexVoice Voice Agent API",
    description="AI-powered customizable voice agent",
    version="2.0.0",
    lifespan=lifespan,
)

# Instrumentation adds middleware + the /metrics route, so it must run at import
# time (before the app starts serving), not in the lifespan.
setup_metrics(app)

app.add_middleware(LoggingMiddleware)
app.add_middleware(MetricsMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[config.WEB_ORIGIN],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(admin_router)
app.include_router(eval_router)
app.include_router(voice_router)
app.include_router(health_router)


@app.get("/")
async def root():
    return {
        "name": "FlexVoice Voice Agent",
        "version": "2.0.0",
        "status": "operational",
        "docs": "/docs",
        "dashboard": "/api/admin",
    }
