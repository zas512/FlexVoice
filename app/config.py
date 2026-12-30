import os

from dotenv import load_dotenv

# .env is the source of truth for local config. load_dotenv(override=True) so
# stale ambient environment variables (e.g. an old REDIS_URL/DATABASE_URL set at
# the OS level) can never silently shadow the documented .env values.
load_dotenv(override=True)


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


class Config:
    # Required core settings
    DATABASE_URL = _required_env("DATABASE_URL")
    JWT_SECRET = _required_env("JWT_SECRET")

    # Admin login (used by prisma/seed.py to seed the users table)
    ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")

    # Twilio
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
    TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")

    # LLM / Voice
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    LLM_MODEL = os.getenv("LLM_MODEL", "gemini-2.5-flash")
    ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
    ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")
    ELEVENLABS_VOICE_NAME = os.getenv("ELEVENLABS_VOICE_NAME", "Rachel")
    ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_flash_v2_5")

    # Google Calendar (service account JSON key path; empty disables calendar integration)
    GOOGLE_SERVICE_ACCOUNT_FILE = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE")
    GOOGLE_CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "primary")

    EVAL_GEMINI_PERCENT = int(os.getenv("EVAL_GEMINI_PERCENT", "0"))
    if not 0 <= EVAL_GEMINI_PERCENT <= 100:
        raise ValueError("EVAL_GEMINI_PERCENT must be between 0 and 100")
    EVAL_MODEL = os.getenv("EVAL_MODEL") or LLM_MODEL

    # Networking
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000")
    WEB_ORIGIN = os.getenv("WEB_ORIGIN", "http://localhost:3000")
    NGROK_URL = os.getenv("NGROK_URL", "http://localhost:8000")

    # App identity / customization defaults (overridden by AgentSettings in the DB when set)
    COMPANY_NAME = os.getenv(
        "COMPANY_NAME", os.getenv("DEALERSHIP_NAME", "FlexVoice Premium Systems")
    )
    COMPANY_HOURS = os.getenv(
        "COMPANY_HOURS",
        os.getenv("DEALERSHIP_HOURS", "Monday through Friday 9 AM to 6 PM"),
    )
    COMPANY_ADDRESS = os.getenv(
        "COMPANY_ADDRESS",
        os.getenv("DEALERSHIP_ADDRESS", "123 Flex Tower, Voice City, CA 90001"),
    )
    COMPANY_PHONE = os.getenv(
        "COMPANY_PHONE", os.getenv("DEALERSHIP_PHONE", "555-9000")
    )
    COMPANY_TIMEZONE = os.getenv("COMPANY_TIMEZONE", "America/Chicago")
    AGENT_NAME = os.getenv("AGENT_NAME", "FlexVoice Agent")
    AGENT_INSTRUCTIONS = os.getenv("AGENT_INSTRUCTIONS")

    # Infra
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

    def unsigned_local_calls(self):
        return (
            self.ENVIRONMENT.lower() == "development"
            and os.getenv("ALLOW_UNSIGNED_LOCAL_CALLS", "").lower() == "true"
        )


config = Config()
