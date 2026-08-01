from fastapi import FastAPI, Request, Form, Depends
from fastapi.responses import Response, JSONResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from twilio.twiml.voice_response import VoiceResponse
import time
from contextlib import asynccontextmanager

from app.agent import VoiceAgent
from app.services.tts_service import ElevenLabsTTS
from app.services.stt_service import DeepgramSTT
from app.services.twilio_handler import TwilioHandler
from app.services.redis_service import RedisService
from app.config import config
from app.db.database import init_db
from app.auth import verify_twilio_request
from app.middleware import RateLimitMiddleware, LoggingMiddleware, MetricsMiddleware
from app.monitoring.metrics import setup_metrics
from app.monitoring.logging_config import logger, get_call_logger
from app.dashboard.routes import router as dashboard_router

# Initialize services
redis_service = RedisService()
tts_service = ElevenLabsTTS()
stt_service = DeepgramSTT()
twilio_handler = TwilioHandler()

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events"""
    # Startup
    logger.info("Starting AutoAce Voice Agent...")
    await init_db()
    await redis_service.connect()
    setup_metrics(app)
    logger.info("AutoAce Voice Agent started successfully!")
    
    yield
    
    # Shutdown
    logger.info("Shutting down AutoAce Voice Agent...")
    await redis_service.disconnect()
    logger.info("AutoAce Voice Agent shut down.")

# Create FastAPI app
app = FastAPI(
    title="AutoAce Voice Agent API",
    description="AI-powered voice agent for car dealerships",
    version="2.0.0",
    lifespan=lifespan
)

# Add middleware
app.add_middleware(LoggingMiddleware)
app.add_middleware(MetricsMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include dashboard routes
app.include_router(dashboard_router)

@app.get("/")
async def root():
    return {
        "name": "AutoAce Voice Agent",
        "version": "2.0.0",
        "status": "operational",
        "docs": "/docs",
        "dashboard": "/dashboard"
    }

@app.post("/voice/incoming")
async def handle_incoming_call(
    request: Request,
    CallSid: str = Form(...),
    From: str = Form(...),
    CallStatus: str = Form(None),
    api_key: str = Depends(verify_twilio_request)
):
    """Handle incoming phone call with Redis session management"""
    call_logger = get_call_logger(CallSid, From)
    call_logger.info("Incoming call received")
    
    try:
        # Create session in Redis
        session_data = {
            "call_sid": CallSid,
            "caller_number": From,
            "started_at": time.time(),
            "status": "active"
        }
        await redis_service.create_session(CallSid, session_data)
        await redis_service.track_active_call(CallSid)
        
        # Create new agent for this call
        agent = VoiceAgent(
            dealership_name=config.DEALERSHIP_NAME,
            redis_service=redis_service,
            call_sid=CallSid
        )
        await agent.initialize_call(CallSid, From)
        
        # Generate greeting
        greeting_text = await agent.get_greeting()
        
        # Convert to speech
        audio_bytes = await tts_service.text_to_speech(greeting_text)
        
        # Create TwiML response
        twiml = twilio_handler.create_gather_response(prompt_audio=audio_bytes)
        
        call_logger.info("Greeting sent to caller")
        return Response(content=twiml, media_type="application/xml")
        
    except Exception as e:
        call_logger.error(f"Incoming call error: {str(e)}", exc_info=True)
        resp = VoiceResponse()
        resp.say("Welcome to the dealership. How can I help you?")
        resp.hangup()
        return Response(content=str(resp), media_type="application/xml")

@app.post("/webhook/gather")
async def handle_gather(
    request: Request,
    CallSid: str = Form(...),
    SpeechResult: str = Form(None),
    Digits: str = Form(None)
):
    """Handle speech/digit input with Redis-backed agent"""
    call_logger = get_call_logger(CallSid)
    
    try:
        # Get agent from Redis session
        session = await redis_service.get_session(CallSid)
        if not session:
            call_logger.warning("No session found, creating new")
            return await handle_incoming_call(request, CallSid=CallSid, From="unknown")
        
        # Get user input
        user_input = SpeechResult if SpeechResult else Digits
        
        if user_input:
            call_logger.info(f"User input: {user_input[:100]}...")
            
            # Recreate agent with Redis session
            agent = VoiceAgent(
                dealership_name=config.DEALERSHIP_NAME,
                redis_service=redis_service,
                call_sid=CallSid
            )
            
            # Process through agent
            response_text = await agent.process_input(user_input)
            
            # Convert to speech
            audio_bytes = await tts_service.text_to_speech(response_text)
            
            # Continue conversation
            twiml = twilio_handler.create_gather_response(prompt_audio=audio_bytes)
        else:
            # No input received
            twiml = twilio_handler.create_gather_response(
                prompt_text="I didn't catch that. Could you please repeat?"
            )
        
        return Response(content=twiml, media_type="application/xml")
        
    except Exception as e:
        call_logger.error(f"Gather error: {str(e)}", exc_info=True)
        resp = VoiceResponse()
        resp.say("I apologize for the technical difficulty. Let me transfer you.")
        resp.hangup()
        return Response(content=str(resp), media_type="application/xml")

@app.post("/webhook/status")
async def handle_status(request: Request):
    """Handle call status updates with Redis cleanup"""
    form_data = await request.form()
    call_sid = form_data.get("CallSid")
    call_status = form_data.get("CallStatus")
    call_duration = form_data.get("CallDuration")
    
    call_logger = get_call_logger(call_sid)
    call_logger.info(f"Call status: {call_status}, Duration: {call_duration}s")
    
    # Clean up completed calls
    if call_status in ["completed", "failed", "busy", "no-answer"]:
        await redis_service.delete_session(call_sid)
        await redis_service.clear_conversation(call_sid)
        await redis_service.untrack_active_call(call_sid)
        
        # Update call log in database
        from app.db.crud import update_call_log
        from app.db.database import AsyncSessionLocal
        
        async with AsyncSessionLocal() as db:
            await update_call_log(
                db, 
                call_sid, 
                duration_seconds=int(call_duration) if call_duration else None,
                outcome=call_status
            )
    
    return JSONResponse({"status": "ok"})

@app.get("/health")
async def health_check():
    """Comprehensive health check"""
    health_status = {
        "status": "healthy",
        "timestamp": time.time(),
        "services": {
            "api": True,
            "postgres": False,
            "redis": False,
            "twilio": bool(config.TWILIO_ACCOUNT_SID),
            "gemini": bool(config.GEMINI_API_KEY),
            "elevenlabs": bool(config.ELEVENLABS_API_KEY),
            "deepgram": bool(config.DEEPGRAM_API_KEY)
        }
    }
    
    # Check PostgreSQL
    try:
        from app.db.database import AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            await db.execute("SELECT 1")
        health_status["services"]["postgres"] = True
    except:
        pass
    
    # Check Redis
    try:
        await redis_service.connect()
        await redis_service.redis_client.ping()
        health_status["services"]["redis"] = True
    except:
        pass
    
    return health_status

@app.get("/metrics")
async def metrics():
    """Prometheus metrics endpoint"""
    from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST
    )