from elevenlabs import ElevenLabs, play, stream
from app.config import config
import io
import base64

class ElevenLabsTTS:
    def __init__(self):
        self.client = ElevenLabs(api_key=config.ELEVENLABS_API_KEY)
        self.voice_id = config.ELEVENLABS_VOICE_ID
    
    async def text_to_speech(self, text: str) -> bytes:
        """Convert text to speech and return audio bytes"""
        try:
            audio = self.client.text_to_speech.convert(
                voice_id=self.voice_id,
                text=text,
                model_id="eleven_flash_v2_5",  # Fast and cost-effective
                output_format="ulaw_8000",  # Twilio compatible format
                optimize_streaming_latency="3",
            )
            
            # Convert generator to bytes
            audio_bytes = b''
            for chunk in audio:
                if isinstance(chunk, bytes):
                    audio_bytes += chunk
                    
            return audio_bytes
            
        except Exception as e:
            print(f"ElevenLabs TTS Error: {e}")
            return b''
    
    async def text_to_speech_stream(self, text: str):
        """Stream audio chunks for real-time playback"""
        try:
            audio_stream = self.client.text_to_speech.convert(
                voice_id=self.voice_id,
                text=text,
                model_id="eleven_flash_v2_5",
                output_format="ulaw_8000",
                optimize_streaming_latency="3",
            )
            
            for chunk in audio_stream:
                yield chunk
                
        except Exception as e:
            print(f"ElevenLabs TTS Stream Error: {e}")
            yield b''