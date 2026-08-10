import asyncio
from datetime import datetime, timedelta
from typing import Any, List, Optional

from app.config import config
from app.services.settings_service import settings_service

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

    async def _calendar_id(self) -> str:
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
    ) -> dict:
        """Create a Google Calendar event."""
        try:
            service = self._get_service()
            settings = await settings_service.get()
            tz = settings["company_timezone"] or "America/Chicago"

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

            def _insert():
                return (
                    service.events()
                    .insert(calendarId=self._calendar_id, body=event)
                    .execute()
                )

            created = await asyncio.to_thread(_insert)
            return {"event_id": created.get("id"), "status": "created", "html_link": created.get("htmlLink")}
        except Exception as e:
            print(f"Google Calendar Error: {e}")
            return {"event_id": None, "status": "error", "error": str(e)}

    async def check_availability(self, date: str) -> List[dict]:
        """Check booked time slots for a given date."""
        try:
            service = self._get_service()
            settings = await settings_service.get()
            tz = settings["company_timezone"] or "America/Chicago"
            offset = "America/Chicago" if tz == "America/Chicago" else tz

            start_of_day = f"{date}T08:00:00"  # naive; tz applied via timeZone below
            end_of_day = f"{date}T19:00:00"

            def _list():
                return (
                    service.events()
                    .list(
                        calendarId=self._calendar_id,
                        timeMin=f"{start_of_day}Z",
                        timeMax=f"{end_of_day}Z",
                        timeZone=offset,
                        singleEvents=True,
                        orderBy="startTime",
                    )
                    .execute()
                )

            result = await asyncio.to_thread(_list)
            return result.get("items", [])
        except Exception as e:
            print(f"Calendar Availability Error: {e}")
            return []
