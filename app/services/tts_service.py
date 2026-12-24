import asyncio
import logging
from typing import Any

import httpx
from elevenlabs.core.api_error import ApiError

from app.config import config
from app.services.settings_service import settings_service

logger = logging.getLogger(__name__)


class ElevenLabsTTS:
    """ElevenLabs text-to-speech using the live AgentSettings voice.

    The client is created lazily (so the app boots without an API key), synthesis runs in
    a thread (the SDK is synchronous), and output is mp3 — the format Twilio <Play> accepts.
    """

    def __init__(self):
        self._client: Any = None
        self._output_format = "mp3_44100"

    def _get_client(self):
        if self._client is None:
            if not config.ELEVENLABS_API_KEY:
                raise RuntimeError("ELEVENLABS_API_KEY is not configured")
            from elevenlabs import ElevenLabs

            self._client = ElevenLabs(api_key=config.ELEVENLABS_API_KEY)
        return self._client

    async def text_to_speech(
        self,
        text: str,
        voice_id: str | None = None,
        model_id: str | None = None,
    ) -> bytes:
        """Convert text to speech and return audio bytes (mp3)."""
        settings = await settings_service.get()
        voice = (
            voice_id or settings["elevenlabs_voice_id"] or config.ELEVENLABS_VOICE_ID
        )
        model = model_id or settings["elevenlabs_model"] or config.ELEVENLABS_MODEL
        stability = settings.get("elevenlabs_stability")
        similarity = settings.get("elevenlabs_similarity")

        def _synthesize() -> bytes:
            client = self._get_client()
            kwargs = {
                "voice_id": voice,
                "text": text,
                "model_id": model,
                "output_format": self._output_format,
            }
            # Persisted voice params (stability / similarity) applied when set.
            if stability is not None or similarity is not None:
                from elevenlabs import VoiceSettings

                kwargs["voice_settings"] = VoiceSettings(
                    stability=stability, similarity_boost=similarity
                )
            audio = client.text_to_speech.convert(**kwargs)
            return b"".join(chunk for chunk in audio if isinstance(chunk, bytes))

        try:
            return await asyncio.to_thread(_synthesize)
        except ApiError, httpx.HTTPError:
            logger.exception("ElevenLabs TTS failed")
            return b""

    async def text_to_speech_stream(self, text: str):
        """Stream audio chunks for real-time playback (used by future streaming paths)."""
        settings = await settings_service.get()
        voice = settings["elevenlabs_voice_id"] or config.ELEVENLABS_VOICE_ID
        model = settings["elevenlabs_model"] or config.ELEVENLABS_MODEL

        def _stream():
            client = self._get_client()
            return client.text_to_speech.convert(
                voice_id=voice,
                text=text,
                model_id=model,
                output_format=self._output_format,
            )

        try:
            for chunk in await asyncio.to_thread(_stream):
                yield chunk
        except ApiError, httpx.HTTPError:
            logger.exception("ElevenLabs TTS stream failed")
            raise
