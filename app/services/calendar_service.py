import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.config import config
from app.services.settings_service import settings_service

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar"]


class GoogleCalendarService:
    """Google Calendar integration using a service account (no interactive OAuth).

    The service is built lazily so the app boots without calendar credentials, and all
    blocking SDK calls run in a thread. Appointment timezone comes from AgentSettings.
    """

    def __init__(self):
        self._service: Any = None

    def _get_service(self):
        if self._service is None:
            if not config.GOOGLE_SERVICE_ACCOUNT_FILE:
                raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_FILE is not configured")
            from google.oauth2 import service_account
            from googleapiclient.discovery import build

            credentials = service_account.Credentials.from_service_account_file(
                config.GOOGLE_SERVICE_ACCOUNT_FILE, scopes=SCOPES
            )
            self._service = build("calendar", "v3", credentials=credentials)
        return self._service

    @property
    def _calendar_id(self) -> str:
        return config.GOOGLE_CALENDAR_ID

    async def create_appointment(
        self,
        customer_name: str,
        phone: str,
        appointment_type: str,
        vehicle_info: str,
        preferred_date: str,
        preferred_time: str,
        duration_minutes: int = 60,
        event_id: str | None = None,
        timezone: str | None = None,
    ) -> dict:
        """Create a Google Calendar event."""
        try:
            service = self._get_service()
            settings = await settings_service.get()
            tz = timezone or settings["company_timezone"]

            date_time_str = f"{preferred_date} {preferred_time}"
            start_time = datetime.strptime(date_time_str, "%Y-%m-%d %H:%M")
            end_time = start_time + timedelta(minutes=duration_minutes)

            event = {
                "summary": f"{appointment_type.upper()}: {customer_name} - {vehicle_info}",
                "description": (
                    f"Customer: {customer_name}\n"
                    f"Phone: {phone}\n"
                    f"Type: {appointment_type}\n"
                    f"Vehicle: {vehicle_info}"
                ),
                "start": {"dateTime": start_time.isoformat(), "timeZone": tz},
                "end": {"dateTime": end_time.isoformat(), "timeZone": tz},
                "reminders": {
                    "useDefault": False,
                    "overrides": [
                        {"method": "email", "minutes": 24 * 60},
                        {"method": "popup", "minutes": 60},
                    ],
                },
            }

            if event_id:
                event["id"] = event_id

            def _insert():
                return (
                    service.events()
                    .insert(calendarId=self._calendar_id, body=event)
                    .execute()
                )

            try:
                created = await asyncio.to_thread(_insert)
            except Exception as exc:
                if (
                    getattr(getattr(exc, "resp", None), "status", None) != 409
                    or not event_id
                ):
                    raise
                created = await asyncio.to_thread(
                    lambda: (
                        service.events()
                        .get(calendarId=self._calendar_id, eventId=event_id)
                        .execute()
                    )
                )
                if created.get("status") == "cancelled":
                    raise RuntimeError("Calendar event was deleted")

            return {
                "event_id": created.get("id"),
                "status": "created",
                "html_link": created.get("htmlLink"),
            }
        except Exception as e:
            logger.exception("Google Calendar Error")
            return {"event_id": None, "status": "error", "error": str(e)}

    async def busy_periods(self, start: datetime, end: datetime, timezone: str):
        tz = ZoneInfo(timezone)
        body = {
            "timeMin": start.replace(tzinfo=tz).isoformat(),
            "timeMax": end.replace(tzinfo=tz).isoformat(),
            "items": [{"id": self._calendar_id}],
        }

        def query():
            response = self._get_service().freebusy().query(body=body).execute()
            calendar = response["calendars"][self._calendar_id]
            if calendar.get("errors"):
                raise RuntimeError("Calendar availability unavailable")
            return [
                (
                    datetime.fromisoformat(span["start"])
                    .astimezone(tz)
                    .replace(tzinfo=None),
                    datetime.fromisoformat(span["end"])
                    .astimezone(tz)
                    .replace(tzinfo=None),
                )
                for span in calendar["busy"]
            ]

        return await asyncio.to_thread(query)

    async def remove_event(self, event_id):
        def remove():
            try:
                self._get_service().events().delete(
                    calendarId=self._calendar_id, eventId=event_id
                ).execute()
            except Exception as exc:
                if getattr(getattr(exc, "resp", None), "status", None) not in {
                    404,
                    410,
                }:
                    raise

        await asyncio.to_thread(remove)
