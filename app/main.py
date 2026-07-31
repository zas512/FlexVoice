from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import Response, JSONResponse
from twilio.twiml.voice_response import VoiceResponse, Gather
from app.agent import VoiceAgent
from app.services.tts_service import ElevenLabsTTS
from app.services.stt_service import DeepgramSTT
from app.services.twilio_handler import TwilioHandler
from app.config import config
from app.db.database import init_db
import json
import base64

app = FastAPI(title="AutoAce Voice Agent API")

# Initialize services
tts_service = ElevenLabsTTS()
stt_service = DeepgramSTT()
twilio_handler = TwilioHandler()

# Store active agents (in production, use Redis)
active_agents = {}

@app.on_event("startup")
async def startup():
    """Initialize database on startup"""
    await init_db()
    print("AutoAce Voice Agent started!")

@app.get("/")
async def root():
    return {"message": "AutoAce Voice Agent API", "status": "running"}

@app.post("/voice/incoming")
async def handle_incoming_call(
    request: Request,
    CallSid: str = Form(...),
    From: str = Form(...),
    CallStatus: str = Form(None)
):
    """Handle incoming phone call"""
    try:
        # Create new agent for this call
        agent = VoiceAgent(dealership_name=config.DEALERSHIP_NAME)
        await agent.initialize_call(CallSid, From)
        active_agents[CallSid] = agent
        
        # Generate greeting
        greeting_text = await agent.get_greeting()
        
        # Convert to speech
        audio_bytes = await tts_service.text_to_speech(greeting_text)
        
        # Create TwiML response
        twiml = twilio_handler.create_gather_response(prompt_audio=audio_bytes)
        
        return Response(content=twiml, media_type="application/xml")
        
    except Exception as e:
        print(f"Incoming Call Error: {e}")
        # Fallback response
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
    """Handle speech/digit input from caller"""
    try:
        agent = active_agents.get(CallSid)
        if not agent:
            # Create new agent if not exists
            agent = VoiceAgent(dealership_name=config.DEALERSHIP_NAME)
            active_agents[CallSid] = agent
        
        # Get user input
        user_input = SpeechResult if SpeechResult else Digits
        
        if user_input:
            # Process through agent
            response_text = await agent.process_input(user_input)
            
            # Convert to speech
            audio_bytes = await tts_service.text_to_speech(response_text)
            
            # Continue conversation
            twiml = twilio_handler.create_gather_response(prompt_audio=audio_bytes)
        else:
            # No input received, prompt again
            twiml = twilio_handler.create_gather_response(
                prompt_text="I didn't catch that. Could you please repeat?"
            )
        
        return Response(content=twiml, media_type="application/xml")
        
    except Exception as e:
        print(f"Gather Error: {e}")
        resp = VoiceResponse()
        resp.say("I'm having trouble. Let me transfer you.")
        resp.hangup()
        return Response(content=str(resp), media_type="application/xml")

@app.post("/webhook/status")
async def handle_status(request: Request):
    """Handle call status updates"""
    form_data = await request.form()
    call_sid = form_data.get("CallSid")
    call_status = form_data.get("CallStatus")
    
    # Clean up completed calls
    if call_status in ["completed", "failed", "busy", "no-answer"]:
        if call_sid in active_agents:
            del active_agents[call_sid]
    
    return JSONResponse({"status": "ok"})

@app.post("/voice/transcribe")
async def transcribe_audio(request: Request):
    """Transcribe audio using Deepgram"""
    try:
        data = await request.json()
        audio_base64 = data.get("audio")
        sample_rate = data.get("sample_rate", 8000)
        
        if audio_base64:
            audio_bytes = base64.b64decode(audio_base64)
            transcript = await stt_service.transcribe_audio(audio_bytes, sample_rate)
            return {"transcript": transcript}
        
        return {"error": "No audio provided"}
        
    except Exception as e:
        return {"error": str(e)}

# Health check endpoint
@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "services": {
            "twilio": bool(config.TWILIO_ACCOUNT_SID),
            "gemini": bool(config.GEMINI_API_KEY),
            "elevenlabs": bool(config.ELEVENLABS_API_KEY),
            "deepgram": bool(config.DEEPGRAM_API_KEY)
        }
    }

# Test endpoint
@app.get("/test/call")
async def test_call():
    """Test the full pipeline"""
    try:
        agent = VoiceAgent(dealership_name=config.DEALERSHIP_NAME)
        
        # Test greeting
        greeting = await agent.get_greeting()
        print(f"Greeting: {greeting}")
        
        # Test conversation
        test_inputs = [
            "I'd like to schedule a service appointment",
            "My car is a 2023 Toyota Camry",
            "Next Tuesday at 2 PM works for me"
        ]
        
        responses = []
        for user_input in test_inputs:
            response = await agent.process_input(user_input)
            responses.append({"input": user_input, "response": response})
        
        return {
            "greeting": greeting,
            "conversation": responses
        }
        
    except Exception as e:
        return {"error": str(e)}