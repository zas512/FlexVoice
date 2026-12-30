import logging
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import uuid4

from prisma.types import AppointmentWhereInput

from app.booking.flow import booking_prompt, clean_phone
from app.booking.schedule import DAYS, intervals, is_open, service_for
from app.config import config
from app.db.crud import create_appointment, update_call_log
from app.db.database import database_session
from app.monitoring.metrics import appointments_booked
from app.services.calendar_service import GoogleCalendarService
from app.services.settings_service import settings_service

logger = logging.getLogger(__name__)
calendar_service = GoogleCalendarService()


async def occupied_periods(db, day):
    days = [(day + timedelta(days=n)).isoformat() for n in (-1, 0, 1)]
    rows = await db.appointment.find_many(where={"preferred_date": {"in": days}})
    periods = []
    for row in rows:
        if (
            row.status in {"cancelled", "canceled", "completed"}
            or not row.preferred_time
        ):
            continue
        start = datetime.fromisoformat(f"{row.preferred_date}T{row.preferred_time}")
        periods.append((start, start + timedelta(minutes=row.duration_minutes)))
    return periods


def overlaps(start, duration, periods):
    end = start + timedelta(minutes=duration)
    return any(
        start < busy_end and end > busy_start for busy_start, busy_end in periods
    )


async def available_times(day_string, duration, settings, requested=None):
    day = date.fromisoformat(day_string)
    midnight = datetime.combine(day, time.min)
    zone = settings["company_timezone"]
    week = settings["weekly_hours"]
    async with database_session() as db:
        busy = await occupied_periods(db, day)
    if config.GOOGLE_SERVICE_ACCOUNT_FILE:
        busy += await calendar_service.busy_periods(
            midnight, midnight + timedelta(days=1), zone
        )

    def free(start):
        return is_open(start, duration, week, zone) and not overlaps(
            start, duration, busy
        )

    request_ok = requested is not None and free(
        datetime.fromisoformat(f"{day_string}T{requested}")
    )
    alternatives = []
    for opening, closing in intervals(week.get(DAYS[day.weekday()], "")):
        for minute in range(opening, closing - duration + 1, 15):
            start = midnight + timedelta(minutes=minute)
            if free(start):
                alternatives.append(start.strftime("%I:%M %p").lstrip("0"))
                if len(alternatives) == 3:
                    return request_ok, alternatives
    return request_ok, alternatives


def receipt(row):
    return {
        "success": True,
        "appointment_id": row.id,
        "message": f"Appointment booked for {row.preferred_date} at {row.preferred_time}.",
    }


async def sync_calendar(appointment_id):
    """A durable pending flag and stable event ID make staff retries idempotent."""
    async with database_session() as db, db.tx(timeout=30000) as tx:
        await tx.execute_raw(
            "SELECT pg_advisory_xact_lock(6842272, $1::int)", appointment_id
        )
        row = await tx.appointment.find_unique(
            where={"id": appointment_id}, include={"customer": True}
        )
        if not row or row.calendar_sync != "pending":
            return
        event_id = row.google_event_id or row.booking_key
        if row.status == "cancelled":
            if event_id:
                await calendar_service.remove_event(event_id)
        else:
            if (
                not row.customer
                or not row.customer.phone
                or not row.appointment_type
                or not row.preferred_date
                or not row.preferred_time
            ):
                raise ValueError(
                    "Calendar sync requires complete appointment and customer details."
                )
            event = await calendar_service.create_appointment(
                row.booking_name or row.customer.name,
                row.customer.phone,
                row.appointment_type,
                "",
                row.preferred_date,
                row.preferred_time,
                row.duration_minutes,
                event_id=event_id,
                timezone=row.booked_timezone,
            )
            if not event.get("event_id"):
                raise RuntimeError("Calendar sync pending")
            event_id = event["event_id"]
        await tx.appointment.update(
            where={"id": row.id},
            data={"calendar_sync": "synced", "google_event_id": event_id},
        )


async def book_appointment(
    customer_phone,
    customer_name,
    appointment_type="service",
    vehicle_make="",
    vehicle_model="",
    vehicle_year="",
    preferred_date="",
    preferred_time="",
    call_sid=None,
    calling_number=None,
    booking_key=None,
    reviewed_duration=None,
    reviewed_timezone=None,
):
    booking_key = booking_key or uuid4().hex
    unavailable = {
        "unavailable": True,
        "message": "That slot is unavailable. What other time works for you?",
    }
    try:
        async with database_session() as db:
            existing = await db.appointment.find_unique(
                where={"booking_key": booking_key}
            )
            if existing:
                return receipt(existing)
        settings = await settings_service.get(force=True)
        service = service_for(appointment_type, settings["services"])
        if not service:
            return {
                "message": "The service list has changed. Please choose an available service.",
                "review": True,
            }
        name, duration = service
        if (reviewed_duration is not None and duration != reviewed_duration) or (
            reviewed_timezone and settings["company_timezone"] != reviewed_timezone
        ):
            return {
                "message": "The schedule changed. Please review the appointment again.",
                "review": True,
            }
        phone = clean_phone(customer_phone)
        details = {
            "customer_name": customer_name,
            "phone": phone,
            "appointment_type": name,
            "preferred_date": preferred_date,
            "preferred_time": preferred_time,
        }
        valid, prompt = booking_prompt(
            details,
            settings["company_timezone"],
            settings["company_hours"],
            weekly_hours=settings["weekly_hours"],
            duration=duration,
        )
        if not valid:
            return {"message": prompt, "review": True}
        start = datetime.fromisoformat(f"{preferred_date}T{preferred_time}")
        external_busy = []
        if config.GOOGLE_SERVICE_ACCOUNT_FILE:
            external_busy = await calendar_service.busy_periods(
                start, start + timedelta(minutes=duration), settings["company_timezone"]
            )
        async with database_session() as db, db.tx() as tx:
            await tx.execute_raw("SELECT pg_advisory_xact_lock(6842271)")
            existing = await tx.appointment.find_unique(
                where={"booking_key": booking_key}
            )
            if existing:
                return receipt(existing)
            busy = await occupied_periods(tx, start.date())
            if overlaps(start, duration, external_busy + busy):
                return unavailable
            customer = await tx.customer.upsert(
                where={"phone": phone},
                data={
                    "create": {"phone": phone, "name": customer_name},
                    "update": {},
                },
            )
            appointment = await create_appointment(
                tx,
                customer.id,
                {
                    "booking_key": booking_key,
                    "call_sid": call_sid,
                    "booking_name": customer_name,
                    "calling_number": clean_phone(calling_number) or None,
                    "appointment_type": name,
                    "duration_minutes": duration,
                    "booked_timezone": settings["company_timezone"],
                    "vehicle_make": vehicle_make,
                    "vehicle_model": vehicle_model,
                    "vehicle_year": vehicle_year,
                    "preferred_date": preferred_date,
                    "preferred_time": preferred_time,
                    "status": "scheduled",
                    "calendar_sync": "pending"
                    if config.GOOGLE_SERVICE_ACCOUNT_FILE
                    else "disabled",
                },
            )
            if call_sid:
                await update_call_log(tx, call_sid, outcome="booked_appointment")
    except Exception:
        logger.exception("Reservation could not be verified")
        return {
            "message": "I couldn't verify the reservation. Say yes to retry the same request."
        }

    appointments_booked.labels(type=name).inc()
    if config.GOOGLE_SERVICE_ACCOUNT_FILE:
        try:
            await sync_calendar(appointment.id)
        except Exception:
            logger.exception("Calendar sync is pending")
    return receipt(appointment)


def caller_appointments(phone: str) -> AppointmentWhereInput:
    # Older reservations predate the stored calling number and used the customer phone.
    return {
        "OR": [
            {"calling_number": phone},
            {"calling_number": None, "customer": {"is": {"phone": phone}}},
        ]
    }


async def check_appointment_status(
    appointment_id: int, caller_number: str | None = None
) -> dict[str, Any]:
    """Check the status of an existing appointment."""
    try:
        async with database_session() as db:
            phone = clean_phone(caller_number)
            if not phone:
                return {
                    "success": False,
                    "message": "I need a verified calling number to check an appointment.",
                }
            appointment = await db.appointment.find_first(
                where={"id": int(appointment_id), **caller_appointments(phone)}
            )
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
    except Exception:
        logger.exception("Appointment lookup failed")
        return {"success": False, "message": "Error checking appointment status."}
