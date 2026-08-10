import asyncio
from typing import Any

from app.config import config


class DeepgramSTT:
    def __init__(self):
        self._deepgram: Any = None

    def _get_client(self):
        if self._deepgram is None:
            if not config.DEEPGRAM_API_KEY:
                raise RuntimeError("DEEPGRAM_API_KEY is not configured")
            from deepgram import DeepgramClient

            self._deepgram = DeepgramClient(config.DEEPGRAM_API_KEY)
        return self._deepgram

    async def transcribe_audio(self, audio_data: bytes, sample_rate: int = 8000) -> str:
        """Transcribe audio using Deepgram's pre-recorded endpoint."""
        try:
            from deepgram import PrerecordedOptions

            client = self._get_client()
            options = PrerecordedOptions(
                model="nova-2",
                language="en-US",
                smart_format=True,
                punctuate=True,
                numerals=True,
            )
            source = {"buffer": audio_data, "mimetype": f"audio/l16;rate={sample_rate}"}

            response = await asyncio.to_thread(
                client.listen.rest.v("1").transcribe_file, source, options
            )
            transcript = response["results"]["channels"][0]["alternatives"][0]["transcript"]
            return transcript.strip()
        except Exception as e:
            print(f"Deepgram STT Error: {e}")
            return ""
