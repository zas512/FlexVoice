from typing import Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str
    password: str


class SettingsUpdate(BaseModel):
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
    status: str = Field(..., max_length=30)
