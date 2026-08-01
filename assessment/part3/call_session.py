"""Call session lifecycle for AutoAce VoIP assessment."""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Protocol


class CallState(str, Enum):
    RINGING = "ringing"
    ACTIVE = "active"
    TRANSFERRING = "transferring"
    ENDED = "ended"
    WEBHOOK_PENDING = "webhook_pending"
    WEBHOOK_DELIVERED = "webhook_delivered"
    WEBHOOK_FAILED = "webhook_failed"

class InvalidTransition(Exception):
    pass

@dataclass
class WebhookResult:
    ok: bool
    status_code: int = 0
    error: Optional[str] = None

class WebhookClient(Protocol):
    async def post(self, payload: dict[str, Any]) -> WebhookResult: ...

@dataclass
class CallSession:
    call_id: str
    dealership_id: str
    from_number: str
    to_number: str
    max_attempts: int = 3
    state: CallState = CallState.RINGING
    transfer_target: Optional[str] = None
    end_reason: Optional[str] = None
    transcript: str = ""
    webhook_attempts: int = 0
    webhook_payload: Optional[dict[str, Any]] = None

    def start_active(self) -> None:
        self._require({CallState.RINGING}, "start_active")
        self.state = CallState.ACTIVE

    def begin_transfer(self, target: str) -> None:
        self._require({CallState.ACTIVE}, "begin_transfer")
        self.transfer_target = target
        self.state = CallState.TRANSFERRING

    def complete_transfer(self) -> None:
        self._require({CallState.TRANSFERRING}, "complete_transfer")
        self.end_reason = "transferred"
        self.state = CallState.ENDED

    def end(self, reason: str) -> None:
        self._require({CallState.ACTIVE, CallState.TRANSFERRING}, "end")
        self.end_reason = reason
        self.state = CallState.ENDED

    def append_transcript(self, text: str) -> None:
        if not text:
            return
        if self.transcript:
            self.transcript = f"{self.transcript} {text}".strip()
        else:
            self.transcript = text.strip()

    def queue_webhook(self) -> dict[str, Any]:
        self._require({CallState.ENDED}, "queue_webhook")
        if self.webhook_payload is None:
            self.webhook_payload = {
                "call_id": self.call_id,
                "dealership_id": self.dealership_id,
                "from_number": self.from_number,
                "to_number": self.to_number,
                "end_reason": self.end_reason,
                "transfer_target": self.transfer_target,
                "transcript": self.transcript,
                "idempotency_key": self.call_id,
            }
        self.state = CallState.WEBHOOK_PENDING
        return self.webhook_payload

    async def deliver_webhook(self, client: WebhookClient) -> WebhookResult:
        # Idempotent return if already delivered
        if self.state == CallState.WEBHOOK_DELIVERED:
            return WebhookResult(ok=True, status_code=200)
        self._require(
            {CallState.WEBHOOK_PENDING, CallState.WEBHOOK_FAILED}, "deliver_webhook"
        )
        if self.webhook_payload is None:
            self.queue_webhook()
        res = await client.post(self.webhook_payload)
        self.webhook_attempts += 1
        if res.ok:
            self.state = CallState.WEBHOOK_DELIVERED
        else:
            if self.webhook_attempts < self.max_attempts:
                self.state = CallState.WEBHOOK_PENDING
            else:
                self.state = CallState.WEBHOOK_FAILED
        return res

    def on_silence_tick(self, seconds_silent: float, threshold_sec: float) -> bool:
        if self.state == CallState.ACTIVE and seconds_silent >= threshold_sec:
            self.end("silence_timeout")
            return True
        return False

    def _require(self, allowed: set[CallState], action: str) -> None:
        if self.state not in allowed:
            raise InvalidTransition(
                f"Cannot {action} from state {self.state.value}; allowed={[s.value for s in allowed]}"
            )