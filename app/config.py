import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # Database
    DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://flexvoice:flexvoice123@localhost:5432/flexvoice_db")
    
    # Twilio
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
    TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")
    
    # Gemini
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    
    # ElevenLabs
    ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
    ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")
    
    # Deepgram
    DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")
    
    # Google Calendar
    GOOGLE_CALENDAR_CREDENTIALS_PATH = os.getenv("GOOGLE_CALENDAR_CREDENTIALS_PATH", "credentials.json")
    GOOGLE_CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "primary")
    
    # Server
    NGROK_URL = os.getenv("NGROK_URL", "http://localhost:8000")
    
    # Company Info (configurable per company)
    COMPANY_NAME = os.getenv("COMPANY_NAME", os.getenv("DEALERSHIP_NAME", "FlexVoice Premium Systems"))
    COMPANY_HOURS = os.getenv("COMPANY_HOURS", os.getenv("DEALERSHIP_HOURS", "Monday through Friday 9 AM to 6 PM"))
    COMPANY_ADDRESS = os.getenv("COMPANY_ADDRESS", os.getenv("DEALERSHIP_ADDRESS", "123 Flex Tower, Voice City, CA 90001"))
    COMPANY_PHONE = os.getenv("COMPANY_PHONE", os.getenv("DEALERSHIP_PHONE", "555-9000"))

    # Backwards compatibility compatibility mappings
    DEALERSHIP_NAME = COMPANY_NAME
    DEALERSHIP_HOURS = COMPANY_HOURS
    DEALERSHIP_ADDRESS = COMPANY_ADDRESS
    DEALERSHIP_PHONE = COMPANY_PHONE

    # Agent Customization
    AGENT_NAME = os.getenv("AGENT_NAME", "FlexVoice Agent")
    AGENT_INSTRUCTIONS = os.getenv("AGENT_INSTRUCTIONS")

    # Redis
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "flexvoice_redis")

    # Security
    SECRET_KEY = os.getenv("SECRET_KEY", "change-this-in-production-use-random-string")
    API_KEY = os.getenv("API_KEY", "flexvoice-internal-key")

    # Monitoring
    PROMETHEUS_MULTIPROC_DIR = os.getenv("PROMETHEUS_MULTIPROC_DIR", "/tmp")
    ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

config = Config()