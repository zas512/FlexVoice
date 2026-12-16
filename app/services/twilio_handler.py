from twilio.twiml.voice_response import VoiceResponse, Gather

from app.config import config


class TwilioHandler:
    """Builds TwiML responses for the call flow.

    Twilio fetches <Play> audio over HTTP(S), so all audio is referenced by public URL
    (see GET /audio/{token}) rather than embedded — data: URIs are not supported by Twilio.
    """

    def __init__(self):
        self.public_base_url = (config.PUBLIC_BASE_URL or config.NGROK_URL).rstrip("/")

    def audio_url(self, token: str) -> str:
        return f"{self.public_base_url}/audio/{token}"

    def create_gather_response(self, prompt_text: str = None, prompt_audio_url: str = None) -> str:
        """Create a response that plays a prompt and collects speech/DTMF input."""
        resp = VoiceResponse()
        gather = Gather(
            input="speech dtmf",
            timeout=6,
            speech_timeout="auto",
            enhanced=True,
            speech_model="phone_call",
            action="/webhook/gather",
            method="POST",
        )
        if prompt_audio_url:
            gather.play(prompt_audio_url)
        elif prompt_text:
            gather.say(prompt_text, voice="alice")

        resp.append(gather)
        return str(resp)

    def create_call_response(self, audio_url: str = None, text: str = None) -> str:
        """Create a TwiML response with audio or text, then gather input."""
        return self.create_gather_response(
            prompt_text=text, prompt_audio_url=audio_url
        )

    def end_call(self, message: str = None, audio_url: str = None) -> str:
        """End the call with an optional goodbye message or audio."""
        resp = VoiceResponse()
        if audio_url:
            resp.play(audio_url)
        elif message:
            resp.say(message, voice="alice")
        resp.hangup()
        return str(resp)
