import asyncio
import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from prisma.types import AppointmentUpdateInput

from app.api.admin.analytics import AnalyticsService
from app.api.admin.schemas import (
    AppointmentUpdate,
    LoginRequest,
    SettingsUpdate,
    SynthesizeRequest,
)
from app.auth import (
    Token,
    authenticate_user,
    create_access_token,
    get_current_active_user,
)
from app.booking.reservations import sync_calendar
from app.config import config
from app.db.database import database_session
from app.guardrails import Guardrails
from app.services.settings_service import settings_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin"])
analytics = AnalyticsService()


# --- Auth ----------------------------------------------------------------------
@router.post("/login", response_model=Token)
async def login(body: LoginRequest):
    user = await authenticate_user(body.username, body.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    access_token = create_access_token(
        data={"sub": user["username"]},
        expires_delta=timedelta(minutes=60 * 8),
    )
    return {"access_token": access_token, "token_type": "bearer"}


# --- Settings ------------------------------------------------------------------
@router.get("/guardrails/events")
async def guardrail_events(_: str = Depends(get_current_active_user)):
    async with database_session() as db:
        return await db.guardrailevent.find_many(order={"id": "desc"}, take=50)


@router.put("/guardrails")
async def save_guardrails(body: Guardrails, _: str = Depends(get_current_active_user)):
    saved = await settings_service.update({"guardrails": body.model_dump()})
    if saved.get("guardrails_unavailable"):
        raise HTTPException(503, detail="Unable to verify saved guardrails.")
    return saved["guardrails"]


@router.get("/settings")
async def get_settings(_: str = Depends(get_current_active_user)):
    settings = await settings_service.get(force=True)
    if settings.get("guardrails_unavailable"):
        raise HTTPException(503, detail="Settings unavailable.")
    return settings


@router.put("/settings")
async def update_settings(
    body: SettingsUpdate, _: str = Depends(get_current_active_user)
):
    data = body.model_dump(exclude_unset=True)
    try:
        return await settings_service.update(data)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc


# --- Voices --------------------------------------------------------------------
@router.get("/voices")
async def list_voices(_: str = Depends(get_current_active_user)):
    """Proxy the ElevenLabs voice list (API key stays server-side)."""
    if not config.ELEVENLABS_API_KEY:
        return {"voices": [], "message": "ELEVENLABS_API_KEY is not configured"}
    try:
        from elevenlabs import ElevenLabs

        client = ElevenLabs(api_key=config.ELEVENLABS_API_KEY)

        def _fetch():
            return client.voices.get_all()

        result = await asyncio.to_thread(_fetch)
        voices = []
        for v in result.voices:
            settings = getattr(v, "settings", None)
            voices.append(
                {
                    "voice_id": getattr(v, "voice_id", None),
                    "name": getattr(v, "name", None),
                    "labels": getattr(v, "labels", {}) or {},
                    "preview_url": getattr(v, "preview_url", None),
                    "settings": {
                        "stability": getattr(settings, "stability", None),
                        "similarity_boost": getattr(settings, "similarity_boost", None),
                    }
                    if settings
                    else None,
                }
            )
        return {"voices": voices}
    except Exception as e:
        logger.exception("Voices Error")
        return {"voices": [], "message": f"Failed to load voices: {e}"}


@router.post("/voices/synthesize")
async def synthesize(
    body: SynthesizeRequest, _: str = Depends(get_current_active_user)
):
    """Synthesize a short phrase with a chosen voice and return mp3 bytes."""
    if not config.ELEVENLABS_API_KEY:
        raise HTTPException(
            status_code=503, detail="ELEVENLABS_API_KEY is not configured"
        )
    try:
        from elevenlabs import ElevenLabs

        client = ElevenLabs(api_key=config.ELEVENLABS_API_KEY)
        voice_id = (
            body.voice_id or (await settings_service.get())["elevenlabs_voice_id"]
        )
        model_id = body.model_id or (await settings_service.get())["elevenlabs_model"]

        def _synthesize() -> bytes:
            kwargs = {
                "voice_id": voice_id,
                "text": body.text,
                "model_id": model_id,
                "output_format": "mp3_44100",
            }
            if body.stability is not None or body.similarity_boost is not None:
                from elevenlabs import VoiceSettings

                kwargs["voice_settings"] = VoiceSettings(
                    stability=body.stability, similarity_boost=body.similarity_boost
                )
            audio = client.text_to_speech.convert(**kwargs)
            return b"".join(c for c in audio if isinstance(c, bytes))

        mp3 = await asyncio.to_thread(_synthesize)
        if not mp3:
            raise HTTPException(
                status_code=502, detail="Synthesis returned empty audio"
            )
        return Response(content=mp3, media_type="audio/mpeg")
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Synthesize Error")
        raise HTTPException(status_code=502, detail=f"Synthesis failed: {e}")


# --- Dashboard / analytics -----------------------------------------------------
@router.get("/stats")
async def get_stats(_: str = Depends(get_current_active_user)):
    return await analytics.get_dashboard_stats()


@router.get("/calls")
async def get_calls(
    date_from: str | None = None,
    date_to: str | None = None,
    _: str = Depends(get_current_active_user),
):
    return await analytics.get_call_history(date_from, date_to)


@router.get("/callbacks")
async def pending_callbacks(_: str = Depends(get_current_active_user)):
    async with database_session() as db:
        rows = await db.calllog.find_many(
            where={"callback_pending": True}, order={"created_at": "asc"}
        )
    return [{"id": r.id, "phone": r.caller_number, "reason": r.summary} for r in rows]


@router.post("/callbacks/{call_id}/complete")
async def complete_callback(call_id: int, _: str = Depends(get_current_active_user)):
    async with database_session() as db:
        await db.calllog.update_many(
            where={"id": call_id}, data={"callback_pending": False}
        )
    return {"id": call_id}


@router.get("/analytics/calls")
async def get_call_analytics(
    period: str = "24h", _: str = Depends(get_current_active_user)
):
    return await analytics.get_call_analytics(period)


@router.get("/analytics/appointments")
async def get_appointment_analytics(_: str = Depends(get_current_active_user)):
    return await analytics.get_appointment_analytics()


@router.get("/analytics/performance")
async def get_performance_metrics(_: str = Depends(get_current_active_user)):
    return await analytics.get_performance_metrics()


# --- Appointments --------------------------------------------------------------
@router.get("/appointments")
async def list_appointments(
    status: str | None = None, _: str = Depends(get_current_active_user)
):
    from app.db.crud import list_appointments

    async with database_session() as db:
        rows = await list_appointments(db, status=status)
    return [
        {
            "id": a.id,
            "appointment_type": a.appointment_type,
            "vehicle_make": a.vehicle_make,
            "vehicle_model": a.vehicle_model,
            "vehicle_year": a.vehicle_year,
            "preferred_date": a.preferred_date,
            "preferred_time": a.preferred_time,
            "status": a.status,
            "google_event_id": a.google_event_id,
            "duration_minutes": a.duration_minutes,
            "calendar_sync": a.calendar_sync,
            "created_at": a.created_at.isoformat() if a.created_at else None,
            "customer": {
                "name": a.booking_name or a.customer.name,
                "phone": a.customer.phone if a.customer else None,
                "email": a.customer.email if a.customer else None,
            }
            if a.customer
            else None,
        }
        for a in rows
    ]


@router.patch("/appointments/{appointment_id}")
async def update_appointment(
    appointment_id: int,
    body: AppointmentUpdate,
    _: str = Depends(get_current_active_user),
):
    async with database_session() as db, db.tx() as tx:
        await tx.execute_raw(
            "SELECT pg_advisory_xact_lock(6842272, $1::int)", appointment_id
        )
        row = await tx.appointment.find_unique(where={"id": appointment_id})
        if not row:
            raise HTTPException(404, detail="Appointment not found")
        if row.status in {"cancelled", "completed"} and row.status != body.status:
            raise HTTPException(
                409, detail="Create a new booking to reserve another slot."
            )
        data: AppointmentUpdateInput = {"status": body.status}
        if (
            body.status == "cancelled"
            and row.status != "cancelled"
            and row.calendar_sync != "disabled"
        ):
            data["calendar_sync"] = "pending"
        row = await tx.appointment.update(where={"id": appointment_id}, data=data)
    if row is None:
        raise HTTPException(404, detail="Appointment not found")
    if row.calendar_sync == "pending":
        try:
            await sync_calendar(appointment_id)
        except Exception:
            logger.exception("Calendar sync is pending")
    return {"id": row.id, "status": row.status}


@router.post("/appointments/{appointment_id}/calendar-sync")
async def retry_calendar(
    appointment_id: int, _: str = Depends(get_current_active_user)
):
    try:
        await sync_calendar(appointment_id)
    except Exception as exc:
        raise HTTPException(
            502,
            detail="Calendar sync is still pending. Check calendar access and retry.",
        ) from exc
    return {"id": appointment_id}
