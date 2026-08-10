import re
from datetime import datetime
from typing import Any, Dict, Optional

from app.db.crud import create_appointment, update_call_log, get_customer_by_phone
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
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^\d{2}:\d{2}$")


def _clip(value: str, field: str) -> str:
    return (value or "")[: _MAX_LEN.get(field, 200)]


def _clean_phone(phone: str) -> str:
    return re.sub(r"[^\d+]", "", phone or "")[:20]


def _valid_datetime(preferred_date: str, preferred_time: str) -> bool:
    """Date/time must parse and be in the future."""
    if not _DATE_RE.match(preferred_date or "") or not _TIME_RE.match(preferred_time or ""):
        return False
    try:
        dt = datetime.strptime(f"{preferred_date} {preferred_time}", "%Y-%m-%d %H:%M")
    except ValueError:
        return False
    return dt > datetime.now()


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
    phone = _clean_phone(customer_phone)
    name = _clip(customer_name, "customer_name")
    appointment_type = _clip(appointment_type, "appointment_type")
    vehicle_make = _clip(vehicle_make, "vehicle_make")
    vehicle_model = _clip(vehicle_model, "vehicle_model")
    vehicle_year = _clip(vehicle_year, "vehicle_year")

    if not phone or not name:
        return {"success": False, "message": "I need your name and phone number to book an appointment."}
    if not _valid_datetime(preferred_date, preferred_time):
        return {
            "success": False,
            "message": "I'm sorry, that date or time doesn't look valid. Could you provide a date (like 2026-08-20) and time (like 14:30)?",
        }

    try:
        async with AsyncSessionLocal() as db:
            customer = await get_customer_by_phone(db, phone)
            if not customer:
                from app.db.crud import create_customer

                customer = await create_customer(db, name=name, phone=phone)

            vehicle_info = f"{vehicle_year} {vehicle_make} {vehicle_model}".strip()
            calendar_result = await calendar_service.create_appointment(
                customer_name=name,
                phone=phone,
                appointment_type=appointment_type,
                vehicle_info=vehicle_info,
                preferred_date=preferred_date,
                preferred_time=preferred_time,
            )

            appointment = await create_appointment(
                db,
                customer.id,
                {
                    "appointment_type": appointment_type,
                    "vehicle_make": vehicle_make,
                    "vehicle_model": vehicle_model,
                    "vehicle_year": vehicle_year,
                    "preferred_date": preferred_date,
                    "preferred_time": preferred_time,
                    "status": "scheduled",
                    "google_event_id": calendar_result.get("event_id"),
                },
            )

        appointments_booked.labels(type=appointment_type).inc()
        if call_sid:
            async with AsyncSessionLocal() as db:
                await update_call_log(db, call_sid, outcome="booked_appointment")

        return {
            "success": True,
            "appointment_id": appointment.id,
            "message": f"Appointment booked for {preferred_date} at {preferred_time}.",
        }
    except Exception as e:
        print(f"Booking Error: {e}")
        return {
            "success": False,
            "message": "I wasn't able to book the appointment. Would you like to try again or leave a message?",
        }


async def check_appointment_status(appointment_id: int) -> Dict[str, Any]:
    """Check the status of an existing appointment."""
    try:
        async with AsyncSessionLocal() as db:
            appointment = await db.appointment.find_unique(where={"id": int(appointment_id)})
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
