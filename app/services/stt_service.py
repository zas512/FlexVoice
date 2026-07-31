from deepgram import DeepgramClient, PrerecordedOptions, LiveTranscriptionEvents, LiveOptions
import asyncio
from app.config import config
import json

class DeepgramSTT:
    def __init__(self):
        self.deepgram = DeepgramClient(config.DEEPGRAM_API_KEY)
    
    async def transcribe_audio(self, audio_data: bytes, sample_rate: int = 8000) -> str:
        """Transcribe audio using Deepgram's pre-recorded endpoint"""
        try:
            options = PrerecordedOptions(
                model="nova-2",
                language="en-US",
                smart_format=True,
                punctuate=True,
                numerals=True,
            )
            
            source = {"buffer": audio_data, "mimetype": f"audio/l16;rate={sample_rate}"}
            
            response = await asyncio.to_thread(
                self.deepgram.listen.rest.v("1").transcribe_file,
                source,
                options
            )
            
            transcript = response['results']['channels'][0]['alternatives'][0]['transcript']
            return transcript.strip()
            
        except Exception as e:
            print(f"Deepgram STT Error: {e}")
            return ""

class DeepgramLiveTranscriber:
    """For real-time streaming - if needed"""
    def __init__(self):
        self.deepgram = DeepgramClient(config.DEEPGRAM_API_KEY)
        self.dg_connection = None
        
    async def start_stream(self, callback):
        """Start live transcription stream"""
        try:
            self.dg_connection = self.deepgram.listen.live.v("1")
            
            options = LiveOptions(
                model="nova-2",
                language="en-US",
                smart_format=True,
                punctuate=True,
                interim_results=True,
            )
            
            def on_transcript(self, result, **kwargs):
                transcript = result.channel.alternatives[0].transcript
                if transcript and result.is_final:
                    asyncio.create_task(callback(transcript))
            
            self.dg_connection.on(LiveTranscriptionEvents.Transcript, on_transcript)
            
            await self.dg_connection.start(options)
            return self.dg_connection
            
        except Exception as e:
            print(f"Deepgram Live Error: {e}")
            return None