from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from app.booking_flow import booking_prompt, clean_phone
from app.config import config
from app.services.settings_service import settings_service
from app.db.crud import create_appointment, update_call_log
from app.db.database import AsyncSessionLocal
from app.services.calendar_service import GoogleCalendarService
from app.monitoring.metrics import appointments_booked

calendar_service = GoogleCalendarService()

# Basic input guards (defense in depth; the LLM still drives what the caller says)
_MAX_LEN = {
    "customer_name": 120,
    "vehicle_make": 60,
    "vehicle_model": 60,
    "vehicle_year": 4,
    "appointment_type": 30,
}


def _clip(value: str, field: str) -> str:
    return (value or "")[: _MAX_LEN.get(field, 200)]


async def book_appointment(
    customer_phone: str,
    customer_name: str,
    appointment_type: str = "service",
    vehicle_make: str = "",
    vehicle_model: str = "",
    vehicle_year: str = "",
    preferred_date: str = "",
    preferred_time: str = "",
    call_sid: Optional[str] = None,
) -> Dict[str, Any]:
    """Book an appointment: validate inputs, then save to the DB and Google Calendar."""
    phone = clean_phone(customer_phone)
    name = _clip(customer_name, "customer_name")
    appointment_type = _clip(appointment_type, "appointment_type")
    vehicle_make = _clip(vehicle_make, "vehicle_make")
    vehicle_model = _clip(vehicle_model, "vehicle_model")
    vehicle_year = _clip(vehicle_year, "vehicle_year")

    settings = await settings_service.get()
    details = dict(customer_name=name, phone=phone, appointment_type=appointment_type,
                   preferred_date=preferred_date, preferred_time=preferred_time)
    valid, prompt = booking_prompt(details, settings["company_timezone"], settings.get("company_hours"))
    if not valid:
        return {"success": False, "message": prompt}

    start = datetime.fromisoformat(f"{preferred_date}T{preferred_time}")
    duration = timedelta(hours=1)
    unavailable = {"success": False, "unavailable": True,
                   "message": "That time is already booked. What other time works for you?"}
    try:
        if config.GOOGLE_SERVICE_ACCOUNT_FILE and not await calendar_service.slot_is_free(
            start, start + duration, settings["company_timezone"]
        ):
            return unavailable
        async with AsyncSessionLocal() as db:
            async with db.tx() as tx:
                # Serialize the short reservation check and insert for the shared schedule.
                await tx.execute_raw("SELECT pg_advisory_xact_lock(6842271)")
                nearby = [(start + timedelta(days=n)).date().isoformat() for n in (-1, 0, 1)]
                rows = await tx.appointment.find_many(where={"preferred_date": {"in": nearby}})
                for row in rows:
                    if row.status in {"cancelled", "canceled", "completed"} or not row.preferred_time:
                        continue
                    other = datetime.fromisoformat(f"{row.preferred_date}T{row.preferred_time}")
                    if abs(other - start) < duration:
                        return unavailable
                customer = await tx.customer.upsert(
                    where={"phone": phone},
                    data={"create": {"phone": phone, "name": name}, "update": {}},
                )
                appointment = await create_appointment(tx, customer.id, {
                    "appointment_type": appointment_type, "vehicle_make": vehicle_make,
                    "vehicle_model": vehicle_model, "vehicle_year": vehicle_year,
                    "preferred_date": preferred_date, "preferred_time": preferred_time,
                    "status": "scheduled",
                })
    except Exception as exc:
        print(f"Appointment reservation failed: {exc}")
        return {"success": False, "message": "I couldn't verify and reserve that time. Please try again."}

    # The database reservation is authoritative, even if an optional integration fails.
    appointments_booked.labels(type=appointment_type).inc()
    try:
        async with AsyncSessionLocal() as db:
            if call_sid:
                await update_call_log(db, call_sid, outcome="booked_appointment")
            if config.GOOGLE_SERVICE_ACCOUNT_FILE:
                event = await calendar_service.create_appointment(
                    name, phone, appointment_type, f"{vehicle_year} {vehicle_make} {vehicle_model}".strip(),
                    preferred_date, preferred_time,
                )
                if event.get("event_id"):
                    await db.appointment.update(where={"id": appointment.id}, data={"google_event_id": event["event_id"]})
    except Exception as exc:
        print(f"Appointment follow-up failed: {exc}")
    return {"success": True, "appointment_id": appointment.id,
            "message": f"Appointment booked for {preferred_date} at {preferred_time}."}


async def check_appointment_status(appointment_id: int, caller_number: Optional[str] = None) -> Dict[str, Any]:
    """Check the status of an existing appointment."""
    try:
        async with AsyncSessionLocal() as db:
            phone = clean_phone(caller_number)
            if not phone:
                return {"success": False, "message": "I need a verified calling number to check an appointment."}
            appointment = await db.appointment.find_first(where={
                "id": int(appointment_id), "customer": {"is": {"phone": phone}}
            })
            if appointment:
                return {
                    "success": True,
                    "status": appointment.status,
                    "appointment_type": appointment.appointment_type,
                    "date": appointment.preferred_date,
                    "time": appointment.preferred_time,
                }
            return {
                "success": False,
                "message": "I couldn't find that appointment. Can you verify the details?",
            }
    except Exception as e:
        print(f"Appointment Status Error: {e}")
        return {"success": False, "message": "Error checking appointment status."}
