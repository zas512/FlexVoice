import pytest

from call_session import CallSession, CallState, InvalidTransition, WebhookResult


class FakeWebhookClient:
    def __init__(self, results: list[WebhookResult] | None = None):
        self.results = list(results or [])
        self.posts: list[dict] = []

    async def post(self, payload: dict) -> WebhookResult:
        self.posts.append(payload)
        if self.results:
            return self.results.pop(0)
        return WebhookResult(ok=True, status_code=200)


def fresh() -> CallSession:
    return CallSession(
        call_id="call_123",
        dealership_id="dealer_a",
        from_number="+15551110000",
        to_number="+15552220000",
        max_attempts=3,
    )


def test_happy_path_no_transfer():
    s = fresh()
    s.start_active()
    assert s.state == CallState.ACTIVE
    s.append_transcript("Hi, I need an oil change.")
    s.end("hangup")
    assert s.state == CallState.ENDED
    assert s.end_reason == "hangup"
    payload = s.queue_webhook()
    assert s.state == CallState.WEBHOOK_PENDING
    assert payload["call_id"] == "call_123"
    assert payload["idempotency_key"] == "call_123"
    assert payload["transfer_target"] is None
    assert "oil change" in payload["transcript"]


@pytest.mark.asyncio
async def test_webhook_success_and_idempotent_redelivery():
    s = fresh()
    s.start_active()
    s.end("hangup")
    s.queue_webhook()
    client = FakeWebhookClient()
    r1 = await s.deliver_webhook(client)
    assert r1.ok
    assert s.state == CallState.WEBHOOK_DELIVERED
    assert len(client.posts) == 1
    r2 = await s.deliver_webhook(client)
    assert r2.ok
    assert len(client.posts) == 1  # no second POST


@pytest.mark.asyncio
async def test_webhook_retries_then_fails():
    s = fresh()
    s.start_active()
    s.end("hangup")
    s.queue_webhook()
    client = FakeWebhookClient(
        [
            WebhookResult(ok=False, status_code=500, error="boom"),
            WebhookResult(ok=False, status_code=500, error="boom"),
            WebhookResult(ok=False, status_code=500, error="boom"),
        ]
    )
    await s.deliver_webhook(client)
    assert s.state == CallState.WEBHOOK_PENDING
    assert s.webhook_attempts == 1
    await s.deliver_webhook(client)
    assert s.webhook_attempts == 2
    await s.deliver_webhook(client)
    assert s.state == CallState.WEBHOOK_FAILED
    assert s.webhook_attempts == 3


def test_transfer_path():
    s = fresh()
    s.start_active()
    s.begin_transfer("+15553334444")
    assert s.state == CallState.TRANSFERRING
    assert s.transfer_target == "+15553334444"
    s.complete_transfer()
    assert s.state == CallState.ENDED
    assert s.end_reason == "transferred"
    payload = s.queue_webhook()
    assert payload["transfer_target"] == "+15553334444"


def test_invalid_transitions():
    s = fresh()
    with pytest.raises(InvalidTransition):
        s.end("hangup")
    s.start_active()
    with pytest.raises(InvalidTransition):
        s.start_active()
    with pytest.raises(InvalidTransition):
        s.queue_webhook()


def test_silence_watchdog():
    s = fresh()
    s.start_active()
    assert s.on_silence_tick(5, 12) is False
    assert s.state == CallState.ACTIVE
    assert s.on_silence_tick(12, 12) is True
    assert s.state == CallState.ENDED
    assert s.end_reason == "silence_timeout"
