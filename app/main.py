import secrets
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from twilio.twiml.voice_response import VoiceResponse

from app.agent import VoiceAgent
from app.booking_flow import normalized_reply
from app.api.admin.router import router as admin_router
from app.auth import ensure_admin_user, verify_twilio_request
from app.config import config
from app.db.database import AsyncSessionLocal, init_db
from app.middleware import LoggingMiddleware, MetricsMiddleware, rate_limit
from app.monitoring.logging_config import get_call_logger, logger
from app.monitoring.metrics import call_duration, calls_total, service_health, setup_metrics
from app.services.redis_service import RedisService
from app.services.tts_service import ElevenLabsTTS
from app.services.twilio_handler import TwilioHandler

redis_service = RedisService()
tts_service = ElevenLabsTTS()
twilio_handler = TwilioHandler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    logger.info("Starting FlexVoice Voice Agent...")
    if not config.TWILIO_AUTH_TOKEN and not config.unsigned_local_calls():
        raise RuntimeError("Set TWILIO_AUTH_TOKEN or explicitly enable local call simulation in development.")
    await init_db()
    await redis_service.connect()
    try:
        await ensure_admin_user()
    except Exception as e:  # DB may be mid-migration on first boot
        logger.warning(f"Could not ensure admin user: {e}")

    logger.info("FlexVoice started successfully!")
    yield

    logger.info("Shutting down FlexVoice...")
    await redis_service.disconnect()
    logger.info("FlexVoice shut down.")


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


@app.get("/")
async def root():
    return {
        "name": "FlexVoice Voice Agent",
        "version": "2.0.0",
        "status": "operational",
        "docs": "/docs",
        "dashboard": "/api/admin",
    }


async def _cache_audio(audio: bytes) -> str:
    """Store TTS audio in Redis under a short-lived token; return the token."""
    token = secrets.token_urlsafe(16)
    if await redis_service.store_audio(token, audio, ttl=120):
        return token
    return ""


def _error_twiml(message: str) -> str:
    resp = VoiceResponse()
    resp.say(message)
    resp.hangup()
    return str(resp)


# --- Twilio webhooks -----------------------------------------------------------
@app.post("/voice/incoming")
async def handle_incoming_call(request: Request, _: None = Depends(verify_twilio_request), __: None = Depends(rate_limit)):
    form = await request.form()
    call_sid = form.get("CallSid", "")
    from_number = form.get("From", "")
    call_logger = get_call_logger(call_sid, from_number)
    call_logger.info("Incoming call received")

    try:
        await redis_service.create_session(
            call_sid,
            {"call_sid": call_sid, "caller_number": from_number, "started_at": time.time(), "status": "active"},
        )
        await redis_service.track_active_call(call_sid)

        agent = VoiceAgent(redis_service=redis_service, call_sid=call_sid, caller_number=from_number)
        await agent.initialize_call(call_sid, from_number)

        greeting = await agent.get_greeting()
        audio = await tts_service.text_to_speech(greeting)

        if audio and (token := await _cache_audio(audio)):
            twiml = twilio_handler.create_gather_response(
                prompt_audio_url=twilio_handler.audio_url(token)
            )
        else:
            twiml = twilio_handler.create_gather_response(prompt_text=greeting)

        call_logger.info("Greeting sent to caller")
        return Response(content=twiml, media_type="application/xml")
    except Exception as e:
        call_logger.error(f"Incoming call error: {e}", exc_info=True)
        return Response(
            content=_error_twiml("Welcome. We are experiencing technical difficulties. Please call back."),
            media_type="application/xml",
        )


@app.post("/webhook/gather")
async def handle_gather(request: Request, _: None = Depends(verify_twilio_request)):
    form = await request.form()
    call_sid = form.get("CallSid", "")
    from_number = form.get("From", "")
    speech = form.get("SpeechResult")
    digits = form.get("Digits")
    call_logger = get_call_logger(call_sid, from_number)

    session = await redis_service.get_session(call_sid)
    if not session:
        call_logger.warning("No session found for call")
        return Response(
            content=_error_twiml("I'm sorry, I lost track of this call. Please call back."),
            media_type="application/xml",
        )

    await redis_service.track_active_call(call_sid)
    user_input = (speech or digits or "").strip()
    if normalized_reply(user_input) in {"goodbye", "bye", "that's all goodbye", "thank you goodbye"}:
        return Response(content=twilio_handler.end_call("Thanks for calling. Goodbye!"), media_type="application/xml")
    if not user_input:
        twiml = twilio_handler.create_gather_response(
            prompt_text="I didn't catch that. Could you please repeat?"
        )
        return Response(content=twiml, media_type="application/xml")

    # Log only the length, not the transcript (transcripts live in the DB).
    call_logger.info(f"User input received ({len(user_input)} chars)")

    try:
        agent = VoiceAgent(redis_service=redis_service, call_sid=call_sid, caller_number=from_number)
        response_text = await agent.process_input(user_input)
    except Exception as e:
        call_logger.error(f"Gather error: {e}", exc_info=True)
        return Response(
            content=_error_twiml("I could not process that request. Please call back."),
            media_type="application/xml",
        )

    audio = await tts_service.text_to_speech(response_text)
    if audio and (token := await _cache_audio(audio)):
        twiml = twilio_handler.create_gather_response(
            prompt_audio_url=twilio_handler.audio_url(token)
        )
    else:
        twiml = twilio_handler.create_gather_response(prompt_text=response_text)
    return Response(content=twiml, media_type="application/xml")


@app.post("/webhook/status")
async def handle_status(request: Request, _: None = Depends(verify_twilio_request)):
    form = await request.form()
    call_sid = form.get("CallSid")
    call_status = form.get("CallStatus")
    call_duration_str = form.get("CallDuration")
    call_logger = get_call_logger(call_sid)
    call_logger.info(f"Call status: {call_status}")

    terminal = call_status in ["completed", "failed", "busy", "no-answer", "canceled"]
    if terminal:
        await redis_service.delete_session(call_sid)
        await redis_service.clear_conversation(call_sid)
        await redis_service.clear_pending_action(call_sid)
        await redis_service.untrack_active_call(call_sid)

        duration = int(call_duration_str) if call_duration_str and call_duration_str.isdigit() else None
        if duration:
            call_duration.observe(duration)
        calls_total.labels(status=call_status).inc()

        from app.db.crud import create_call_log, update_call_log

        async with AsyncSessionLocal() as db:
            existing = await db.calllog.find_unique(where={"call_sid": call_sid})
            data = {"duration_seconds": duration}
            if existing:
                # Keep a business outcome (e.g. booked_appointment) if one was already recorded.
                if not existing.outcome:
                    data["outcome"] = call_status
                await update_call_log(db, call_sid, **data)
            else:
                await create_call_log(
                    db, {"call_sid": call_sid, "outcome": call_status, "duration_seconds": duration}
                )

    return JSONResponse({"status": "ok"})


@app.get("/audio/{token}")
async def get_audio(token: str):
    """Serve cached TTS audio to Twilio <Play>."""
    audio = await redis_service.get_audio(token)
    if audio is None:
        return Response(status_code=404)
    return Response(content=audio, media_type="audio/mpeg")


# --- Health --------------------------------------------------------------------
@app.get("/health")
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
            "deepgram": bool(config.DEEPGRAM_API_KEY),
        },
    }

    try:
        async with AsyncSessionLocal() as db:
            await db.execute_raw("SELECT 1")
        health_status["services"]["postgres"] = True
    except Exception:
        pass

    try:
        await redis_service.connect()
        await redis_service.redis_client.ping()
        health_status["services"]["redis"] = True
    except Exception:
        pass

    ready = health_status["services"]["postgres"] and health_status["services"]["redis"]
    service_health.labels(service="flexvoice").set(int(ready))
    health_status["status"] = "healthy" if ready else "degraded"
    return JSONResponse(health_status, status_code=200 if ready else 503)
