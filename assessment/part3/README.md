# Part 3 - Coding: Async Call Session Module

This module implements an in-memory `CallSession` state machine for car dealership voice agents, enforcing strict lifecycle state transitions and idempotent post-call webhook delivery.

## Module Structure

- **`call_session.py`** — The `CallSession` state engine, lifecycle state guards, transcript accumulator, silence watchdog, and idempotent webhook delivery logic.
- **`test_call_session.py`** — Pytest suite covering happy-path execution, human transfer routing, invalid state transitions, silence timeout triggers, and webhook retry/idempotency behavior.
- **`requirements.txt`** — Minimum required testing dependencies (`pytest`, `pytest-asyncio`).

## Key Features

1. **Strict Lifecycle State Machine Safeguards**
   All state changes pass through `_require()` validation checking against allowed states for each action. Any out-of-order transition (e.g. attempting to end a call directly from `RINGING`) raises an `InvalidTransition` exception immediately to prevent corrupting call session state.

2. **Call Lifecycle & Human Transfer Protocol**
   Tracks state from `RINGING` → `ACTIVE` → `TRANSFERRING` → `ENDED`. Supports human service desk transfers (`begin_transfer`, `complete_transfer`) while preserving transfer targets and setting automatic end reasons (`"transferred"`).

3. **Silence Watchdog**
   `on_silence_tick(seconds_silent, threshold_sec)` monitors caller audio activity during active calls. If silence meets or exceeds the threshold, it automatically terminates the call session with `end_reason="silence_timeout"`.

4. **Idempotent Webhook Delivery & Retries**
   - **Single Payload Creation:** `queue_webhook()` builds the delivery payload once and moves state to `WEBHOOK_PENDING`.
   - **Retries:** `deliver_webhook(client)` handles failures by tracking `webhook_attempts`. If attempts are below `max_attempts`, it remains in `WEBHOOK_PENDING`; once exhausted, it transitions to `WEBHOOK_FAILED`.
   - **Client-Side Idempotency:** If the session reaches `WEBHOOK_DELIVERED`, subsequent calls to `deliver_webhook()` act as a no-op success (returning `ok=True`) without re-invoking the HTTP POST method. This mitigates duplicate webhook executions during upstream client retries.

5. **Duck-Typed Client Execution**
   `deliver_webhook()` injects an asynchronous `WebhookClient` protocol, ensuring the session engine remains completely decoupled from actual network calls and straightforward to unit-test.

## How to Run Tests

Uses `pytest` and `pytest-asyncio`.

### Step 1 - Install dependencies
```powershell
pip install -r requirements.txt
```

### Step 2 - Run the tests
From the root of the submission folder:
```powershell
pytest Zain_AutoAce_VoIP_Assessment/part3/test_call_session.py -v
```
Or, from inside `part3/`:
```powershell
pytest -v
```