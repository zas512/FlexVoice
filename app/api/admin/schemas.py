from typing import Optional

from pydantic import BaseModel, Field, field_validator
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from app.schedule import validate_week


class LoginRequest(BaseModel):
    username: str
    password: str


class SettingsUpdate(BaseModel):
    weekly_hours: dict[str, str] | None = None
    services: dict[str, int] | None = None

    @field_validator("weekly_hours")
    @classmethod
    def valid_week(cls, value):
        return validate_week(value) if value is not None else value

    @field_validator("services")
    @classmethod
    def valid_services(cls, value):
        if value is None:
            return None
        if not value or any(not k.strip() or k != k.strip() or len(k) > 80 or not 1 <= v <= 720 for k, v in value.items()):
            raise ValueError("Each service needs a name and a duration of 1 to 720 minutes.")
        if len({k.casefold() for k in value}) != len(value):
            raise ValueError("Service names must be unique.")
        return value

    @field_validator("company_timezone")
    @classmethod
    def valid_zone(cls, value):
        try:
            if value is not None:
                ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown business timezone.") from exc
        return value

    agent_name: Optional[str] = Field(default=None, max_length=120)
    greeting: Optional[str] = Field(default=None, max_length=2000)
    company_name: Optional[str] = Field(default=None, max_length=200)
    company_hours: Optional[str] = Field(default=None, max_length=500)
    company_address: Optional[str] = Field(default=None, max_length=500)
    company_phone: Optional[str] = Field(default=None, max_length=30)
    company_timezone: Optional[str] = Field(default=None, max_length=80)
    elevenlabs_voice_id: Optional[str] = Field(default=None, max_length=100)
    elevenlabs_voice_name: Optional[str] = Field(default=None, max_length=120)
    elevenlabs_model: Optional[str] = Field(default=None, max_length=80)
    elevenlabs_stability: Optional[float] = Field(default=None, ge=0, le=1)
    elevenlabs_similarity: Optional[float] = Field(default=None, ge=0, le=1)
    llm_model: Optional[str] = Field(default=None, max_length=80)
    agent_instructions: Optional[str] = Field(default=None, max_length=8000)


class SynthesizeRequest(BaseModel):
    text: str = Field(default="Hi, thanks for calling! How can I help you?", max_length=500)
    voice_id: Optional[str] = Field(default=None, max_length=100)
    model_id: Optional[str] = Field(default=None, max_length=80)
    stability: Optional[float] = Field(default=None, ge=0, le=1)
    similarity_boost: Optional[float] = Field(default=None, ge=0, le=1)


class AppointmentUpdate(BaseModel):
    status: Literal["scheduled", "confirmed", "cancelled", "completed"]
