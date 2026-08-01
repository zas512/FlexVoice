import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # Database
    DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://autoace:autoace123@localhost:5432/autoace_db")
    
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
    
    # Dealership Info (configurable per dealership)
    DEALERSHIP_NAME = os.getenv("DEALERSHIP_NAME", "AutoAce Premium Motors")
    DEALERSHIP_HOURS = os.getenv("DEALERSHIP_HOURS", "Monday through Friday 9 AM to 7 PM, Saturday 10 AM to 5 PM")
    DEALERSHIP_ADDRESS = os.getenv("DEALERSHIP_ADDRESS", "1234 Auto Drive, Car City, CA 90210")
    DEALERSHIP_PHONE = os.getenv("DEALERSHIP_PHONE", "555-0123")

    # Redis
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "autoace_redis")

    # Security
    SECRET_KEY = os.getenv("SECRET_KEY", "change-this-in-production-use-random-string")
    API_KEY = os.getenv("API_KEY", "autoace-internal-key")

    # Monitoring
    PROMETHEUS_MULTIPROC_DIR = os.getenv("PROMETHEUS_MULTIPROC_DIR", "/tmp")
    ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

config = Config()