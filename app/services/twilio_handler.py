from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Gather, Say, Play
from app.config import config
import base64

class TwilioHandler:
    def __init__(self):
        self.client = Client(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN)
        self.phone_number = config.TWILIO_PHONE_NUMBER
    
    def create_call_response(self, audio_bytes: bytes = None, text: str = None) -> str:
        """Create TwiML response with audio or text"""
        resp = VoiceResponse()
        
        if audio_bytes:
            # Convert audio to base64 for Twilio <Play>
            audio_base64 = base64.b64encode(audio_bytes).decode('utf-8')
            resp.play(f"data:audio/mulaw;base64,{audio_base64}")
        elif text:
            resp.say(text, voice='alice', language='en-US')
        
        # Add gather for speech input
        gather = Gather(
            input='speech dtmf',
            timeout=3,
            speech_timeout='auto',
            enhanced=True,
            speech_model='phone_call',
            action='/webhook/gather',
            method='POST'
        )
        resp.append(gather)
        
        return str(resp)
    
    def create_gather_response(self, prompt_text: str = None, prompt_audio: bytes = None) -> str:
        """Create response that expects user input"""
        resp = VoiceResponse()
        
        gather = Gather(
            input='speech dtmf',
            timeout=3,
            speech_timeout='auto',
            enhanced=True,
            speech_model='phone_call',
            action='/webhook/gather',
            method='POST'
        )
        
        if prompt_audio:
            audio_base64 = base64.b64encode(prompt_audio).decode('utf-8')
            gather.play(f"data:audio/mulaw;base64,{audio_base64}")
        elif prompt_text:
            gather.say(prompt_text, voice='alice')
        
        resp.append(gather)
        return str(resp)
    
    def end_call(self, message: str = None, audio: bytes = None) -> str:
        """End the call with optional goodbye message"""
        resp = VoiceResponse()
        
        if audio:
            audio_base64 = base64.b64encode(audio).decode('utf-8')
            resp.play(f"data:audio/mulaw;base64,{audio_base64}")
        elif message:
            resp.say(message, voice='alice')
        
        resp.hangup()
        return str(resp)