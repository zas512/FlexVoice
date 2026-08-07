import os

from dotenv import load_dotenv

load_dotenv()


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


class Config:
    DATABASE_URL = _required_env("DATABASE_URL")
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
    TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
    ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")
    DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")
    GOOGLE_CALENDAR_CREDENTIALS_PATH = os.getenv(
        "GOOGLE_CALENDAR_CREDENTIALS_PATH", "credentials.json"
    )
    GOOGLE_CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "primary")
    NGROK_URL = os.getenv("NGROK_URL", "http://localhost:8000")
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
    DEALERSHIP_NAME = COMPANY_NAME
    DEALERSHIP_HOURS = COMPANY_HOURS
    DEALERSHIP_ADDRESS = COMPANY_ADDRESS
    DEALERSHIP_PHONE = COMPANY_PHONE
    AGENT_NAME = os.getenv("AGENT_NAME", "FlexVoice Agent")
    AGENT_INSTRUCTIONS = os.getenv("AGENT_INSTRUCTIONS")
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    REDIS_PASSWORD = os.getenv("REDIS_PASSWORD")
    JWT_SECRET = os.getenv("JWT_SECRET")
    PROMETHEUS_MULTIPROC_DIR = os.getenv("PROMETHEUS_MULTIPROC_DIR")
    ENVIRONMENT = os.getenv("ENVIRONMENT", "development")


config = Config()
