import secrets
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Form
from fastapi.responses import JSONResponse, Response
from twilio.twiml.voice_response import VoiceResponse

from app.agent import VoiceAgent
from app.auth import verify_twilio_request
from app.booking.flow import normalized_reply
from app.db.crud import create_call_log, update_call_log
from app.db.database import database_session
from app.middleware import rate_limit
from app.monitoring.logging_config import get_call_logger
from app.monitoring.metrics import call_duration, calls_total
from app.services.redis_service import redis_service
from app.services.tts_service import ElevenLabsTTS
from app.services.twilio_handler import TwilioHandler

router = APIRouter()
tts_service = ElevenLabsTTS()
twilio_handler = TwilioHandler()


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
@router.post(
    "/voice/incoming",
    dependencies=[Depends(verify_twilio_request), Depends(rate_limit)],
)
async def handle_incoming_call(
    call_sid: Annotated[str, Form(alias="CallSid")],
    from_number: Annotated[str, Form(alias="From")] = "",
):
    call_logger = get_call_logger(call_sid, from_number)
    call_logger.info("Incoming call received")

    try:
        await redis_service.create_session(
            call_sid,
            {
                "call_sid": call_sid,
                "caller_number": from_number,
                "started_at": time.time(),
                "status": "active",
            },
        )
        await redis_service.track_active_call(call_sid)

        agent = VoiceAgent(
            redis_service=redis_service, call_sid=call_sid, caller_number=from_number
        )
        await agent.initialize_call(call_sid, from_number)

        greeting = await agent.get_greeting()
        return await _spoken_gather(greeting)
    except Exception:
        call_logger.exception("Incoming call error")
        return Response(
            content=_error_twiml(
                "Welcome. We are experiencing technical difficulties. Please call back."
            ),
            media_type="application/xml",
        )


@router.post("/webhook/gather", dependencies=[Depends(verify_twilio_request)])
async def handle_gather(
    call_sid: Annotated[str, Form(alias="CallSid")],
    from_number: Annotated[str, Form(alias="From")] = "",
    speech: Annotated[str, Form(alias="SpeechResult")] = "",
    digits: Annotated[str, Form(alias="Digits")] = "",
):
    call_logger = get_call_logger(call_sid, from_number)

    session = await redis_service.get_session(call_sid)
    if not session:
        call_logger.warning("No session found for call")
        return Response(
            content=_error_twiml(
                "I'm sorry, I lost track of this call. Please call back."
            ),
            media_type="application/xml",
        )

    await redis_service.track_active_call(call_sid)
    user_input = (speech or digits or "").strip()
    if normalized_reply(user_input) in {
        "goodbye",
        "bye",
        "that's all goodbye",
        "thank you goodbye",
    }:
        return Response(
            content=twilio_handler.end_call("Thanks for calling. Goodbye!"),
            media_type="application/xml",
        )
    # Log only the length, not the transcript (transcripts live in the DB).
    call_logger.info(f"User input received ({len(user_input)} chars)")

    try:
        agent = VoiceAgent(
            redis_service=redis_service,
            call_sid=call_sid,
            caller_number=session.get("caller_number", from_number),
        )
        response_text = await agent.process_input(
            user_input, started_at=session.get("started_at")
        )
        if agent.end_call:
            return Response(
                content=twilio_handler.end_call(response_text),
                media_type="application/xml",
            )
    except Exception:
        call_logger.exception("Gather error")
        return Response(
            content=_error_twiml("I could not process that request. Please call back."),
            media_type="application/xml",
        )

    return await _spoken_gather(response_text)


async def _spoken_gather(response_text: str) -> Response:
    audio = await tts_service.text_to_speech(response_text)
    if audio and (token := await _cache_audio(audio)):
        twiml = twilio_handler.create_gather_response(
            prompt_audio_url=twilio_handler.audio_url(token)
        )
    else:
        twiml = twilio_handler.create_gather_response(prompt_text=response_text)
    return Response(content=twiml, media_type="application/xml")


@router.post("/webhook/status", dependencies=[Depends(verify_twilio_request)])
async def handle_status(
    call_sid: Annotated[str, Form(alias="CallSid")],
    call_status: Annotated[str, Form(alias="CallStatus")],
    call_duration_str: Annotated[str, Form(alias="CallDuration")] = "",
):
    call_logger = get_call_logger(call_sid)
    call_logger.info(f"Call status: {call_status}")

    terminal = call_status in ["completed", "failed", "busy", "no-answer", "canceled"]
    if terminal:
        await redis_service.delete_session(call_sid)
        await redis_service.clear_conversation(call_sid)
        await redis_service.clear_pending_action(call_sid)
        await redis_service.untrack_active_call(call_sid)

        duration = (
            int(call_duration_str)
            if call_duration_str and call_duration_str.isdigit()
            else None
        )
        if duration:
            call_duration.observe(duration)
        calls_total.labels(status=call_status).inc()

        async with database_session() as db:
            existing = await db.calllog.find_unique(where={"call_sid": call_sid})
            data: dict[str, int | str | None] = {"duration_seconds": duration}
            if existing:
                # Keep a business outcome (e.g. booked_appointment) if one was already recorded.
                if not existing.outcome:
                    data["outcome"] = call_status
                await update_call_log(db, call_sid, **data)
            else:
                await create_call_log(
                    db,
                    {
                        "call_sid": call_sid,
                        "outcome": call_status,
                        "duration_seconds": duration,
                    },
                )

            if existing and existing.evaluation_trace:
                await db.execute_raw(
                    "INSERT INTO evaluations (call_sid) VALUES ($1) ON CONFLICT (call_sid) DO NOTHING",
                    call_sid,
                )

    return JSONResponse({"status": "ok"})


@router.get("/audio/{token}")
async def get_audio(token: str):
    """Serve cached TTS audio to Twilio <Play>."""
    audio = await redis_service.get_audio(token)
    if audio is None:
        return Response(status_code=404)
    return Response(content=audio, media_type="audio/mpeg")
