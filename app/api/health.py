import logging
import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.config import config
from app.db.database import database_session
from app.monitoring.metrics import service_health
from app.services.redis_service import redis_service

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health")
async def health_check():
    health_status = {
        "status": "healthy",
        "timestamp": time.time(),
        "services": {
            "api": True,
            "postgres": False,
            "redis": False,
            "twilio": bool(config.TWILIO_ACCOUNT_SID),
            "gemini": bool(config.GEMINI_API_KEY),
            "elevenlabs": bool(config.ELEVENLABS_API_KEY),
        },
    }

    try:
        async with database_session() as db:
            await db.execute_raw("SELECT 1")
        health_status["services"]["postgres"] = True
    except Exception:
        logger.exception("PostgreSQL readiness probe failed")

    try:
        client = await redis_service.connect()
        await client.ping()
        health_status["services"]["redis"] = True
    except Exception:
        logger.exception("Redis readiness probe failed")

    ready = health_status["services"]["postgres"] and health_status["services"]["redis"]
    service_health.labels(service="flexvoice").set(int(ready))
    health_status["status"] = "healthy" if ready else "degraded"
    return JSONResponse(health_status, status_code=200 if ready else 503)
