# Part 1 - Call Path Design (Inbound AI Service Booking)

This document outlines the end-to-end design for an inbound AI service advisor call path, serving auto dealerships under a multi-tenant model.

---

## 1. Components & Call Flow Diagram

```mermaid
graph TD
    Caller[Caller - PSTN / Mobile]

    subgraph Telecom & SIP Layer
        Telnyx[SIP Trunk Provider / Telnyx]
        LK_SIP[LiveKit SIP Gateway]
    end

    subgraph WebRTC & Orchestration Layer
        LK_Server[LiveKit Server]
        Agent_Orch[Agent Dispatcher / Orchestrator]
    end

    subgraph Worker Layer - Multi-Tenant Isolated
        Agent_Worker[Agent Call Worker - Python]
        VAD[VAD - e.g. Silero]
        STT[STT - e.g. Deepgram/AssemblyAI]
        LLM[LLM - fast/low-latency model]
        TTS[TTS - e.g. ElevenLabs]
    end

    subgraph Platform & Backend Layer
        Dealership_API[Dealership API - Customer/Booking]
        Webhook_Receiver[Dealership Platform Webhook Receiver]
        S3_Recordings[Durable Storage - S3/GCS]
    end

    Caller -->|E.164 dialing| Telnyx
    Telnyx -->|SIP INVITE / SDP - UDP 5060| LK_SIP
    LK_SIP -->|Create room + token| LK_Server
    LK_Server -->|room.created event| Agent_Orch
    Agent_Orch -->|Dispatch job| Agent_Worker
    Agent_Worker -->|Join room - WebRTC SDP offer/answer| LK_Server

    LK_Server <-->|RTP audio - WebRTC/UDP| Agent_Worker

    Agent_Worker -->|1. Raw audio| VAD
    VAD -->|2. Speech boundaries| STT
    STT -->|3. Transcribed text| LLM
    LLM -->|4. Response text| TTS
    TTS -->|5. Synthesized audio| Agent_Worker

    LLM -->|HTTP GET/POST - JSON| Dealership_API

    LK_Server -->|Egress recording| S3_Recordings
    Agent_Worker -->|On hangup: call data| Webhook_Receiver
```

### Component details and protocols

1. **PSTN → SIP trunk (Telnyx).** Caller dials an E.164 number (`+18005550199`). The call enters the carrier's SIP network from the public phone system.
2. **SIP trunk → SIP gateway.** Telnyx sends a `SIP INVITE` with an SDP payload - signaling typically over UDP/TCP 5060, RTP media over a 10000–20000 port range - to our SIP gateway. The gateway is a Back-to-Back User Agent (B2BUA): it terminates the SIP/RTP leg and bridges it into WebRTC.
3. **SIP gateway → room server.** The gateway authenticates the call, resolves the dialed number, and creates a room named after the call's unique SIP identifier. Room creation fires a `room.created` event to the dispatcher.
4. **Dispatcher → agent worker.** The dispatcher assigns a worker from a running pool. The worker joins with a generated token - SDP offer/answer, ICE negotiation - and subscribes to the caller's audio track.
5. **Worker's internal pipeline.** VAD detects speech boundaries in the raw audio → STT streams the segment to a transcription provider over WebSocket → the LLM decides the response (and calls tools when needed) → TTS synthesizes the reply → audio is published back into the room.
6. **Dealership API and webhook.** The LLM calls HTTP tools (customer lookup, booking) mid-call. On hangup, a webhook delivers duration, status, recording URL, and transcript to the dealership platform.

---

## 2. Identity & Routing

### Data model

```sql
CREATE TABLE dealerships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE agent_personas (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dealership_id UUID REFERENCES dealerships(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    system_prompt TEXT NOT NULL,
    voice_id VARCHAR(100) NOT NULL,        -- e.g. TTS voice ID
    greeting_message TEXT NOT NULL,
    transfer_destination VARCHAR(20) NOT NULL  -- E.164 service desk number
);

CREATE TABLE incoming_numbers (
    did VARCHAR(20) PRIMARY KEY,           -- E.164, e.g. '+18005550199'
    dealership_id UUID REFERENCES dealerships(id) ON DELETE CASCADE,
    persona_id UUID REFERENCES agent_personas(id) ON DELETE CASCADE,
    is_active BOOLEAN DEFAULT TRUE
);
```

### Routing flow

1. **Inbound call arrives.** The SIP INVITE's `To` header carries the dialed number (`sip:+18005550199@sip.example.com`).
2. **Lookup.** The gateway (or a lightweight routing worker in front of it) looks up that DID in `incoming_numbers`. No match → fail closed with a generic "sorry, this number isn't in service" rather than defaulting to any dealership.
3. **Room metadata injection.** Before the agent worker ever joins, the room's metadata is set to the resolved context:
   ```json
   {
     "dealership_id": "84a7e9b0-...",
     "dealership_name": "Example Toyota",
     "persona_id": "c1a2b3c4-...",
     "voice_id": "voice_abc123",
     "system_prompt": "...",
     "greeting_message": "Hi, thanks for calling Example Toyota...",
     "transfer_destination": "+18005550123"
   }
   ```
4. **Worker configuration.** The worker reads this metadata on join and configures itself entirely from it - prompt, voice, transfer target. It never hardcodes which dealership it's serving, which is what makes a shared worker pool safe to run multi-tenant: the isolation lives in config and room state, not in separate code paths per dealership.

**Other identifiers stored per call:** our own `call_id` (generated at INVITE time - this becomes the idempotency key used everywhere downstream, including the webhook), caller ANI, dialed DID, and the SIP trunk's own call-id for tracing back to the carrier if needed.

---

## 3. Call Lifecycle States

```mermaid
stateDiagram-v2
    [*] --> InviteReceived : SIP INVITE from trunk
    InviteReceived --> Ringing : 180 Ringing / room created
    Ringing --> Connected : 200 OK / WebRTC handshake complete
    Connected --> Active : Greeting spoken / VAD loop active

    state Active {
        [*] --> Conversing
        Conversing --> CustomerLookup : LLM calls lookup_customer
        CustomerLookup --> Conversing
        Conversing --> BookingAppointment : LLM calls book_appointment
        BookingAppointment --> Conversing
    }

    Active --> Transferring : caller asked for human OR 2x booking failure
    Active --> Disconnecting : hangup / session complete

    Transferring --> Disconnecting : SIP REFER sent and confirmed
    Disconnecting --> PostProcessing : media closed, egress finished
    PostProcessing --> WebhookDelivered : webhook 200 OK
    PostProcessing --> WebhookFailed : retries exhausted

    WebhookDelivered --> [*]
    WebhookFailed --> [*]
```

- **InviteReceived** - gateway receives the INVITE.
- **Ringing** - `180 Ringing` sent (early media ringback), room initialized.
- **Connected** - WebRTC handshake done, gateway returns `200 OK`.
- **Active** - worker joined, greeting spoken, VAD/STT/LLM/TTS loop running; `CustomerLookup`/`BookingAppointment` are sub-states of tool calls.
- **Transferring** - media muted, SIP `REFER` dispatched to the trunk.
- **Disconnecting** - `BYE` sent or received, room torn down.
- **PostProcessing** - recording finalized, transcript assembled.
- **WebhookDelivered / WebhookFailed** - final state; failed deliveries go to a dead-letter queue for retry/alerting.

Every transition above is written to an append-only `call_events` table keyed by `call_id`. That log is what makes the worker-crash recovery in section 5, and the incident debugging in Part 2, possible after the fact - the state doesn't only live in a process's memory.

---

## 4. Failure Modes & System Behavior

| # | Failure | Detection signal | Caller experience | Logging / alerting |
|---|---|---|---|---|
| 1 | **STT/TTS provider outage** | WebSocket drop or `5xx` from the voice API | Agent goes silent; after a bounded silence timeout, gateway plays a pre-recorded apology and transfers | `ERROR` with stack trace; page if voice-API error rate > 2% over 5 min |
| 2 | **Dealership API timeout** (lookup/booking) | Client `ConnectTimeout`/`ReadTimeout` past threshold | Agent says it's having trouble reaching the booking system, offers to transfer to the service desk after repeated failure | `WARNING` with endpoint + `call_id`; circuit breaker per dealership so one dealership's outage doesn't stall others |
| 3 | **WebRTC ICE failure** | Connection state → `failed`/`disconnected` | Silence or static, then dropped call | `ERROR` with ICE details; metric `webrtc.ice.failures` |
| 4 | **SIP/media mismatch** | `488 Not Acceptable`, or no RTP received for N seconds | Call fails to connect, or drops right after answer | SIP trace captured; alert on elevated `4xx`/`5xx` rate |
| 5 | **Double-booking race** | DB unique-violation (e.g. Postgres `23505`) on the appointment insert | Agent says the slot was just taken, offers another slot or a transfer | `INFO`, metric `booking.conflict` incremented, retry with a fresh slot |
| 6 | **No worker available** (pool exhausted) | Dispatch queue depth / dispatch timeout | Longer ringback, then a hold message or overflow to a queue - never silent | Autoscale on queue depth; hard cap with a graceful overflow path |
| 7 | **Transfer target doesn't answer** | No answer within transfer timeout | Told "let me get you to someone," then offered voicemail/callback if unanswered | Timeout on the transfer attempt; urgent flag on the eventual webhook so the dealership follows up |
| 8 | **Webhook endpoint down/slow** | Non-200 or timeout on POST | No caller impact - happens post-hangup | Retry with backoff + `call_id` idempotency key; dead-letter queue with alerting and a manual replay path |

---

## 5. Worker Crash Mid-Call

```mermaid
sequenceDiagram
    autonumber
    actor Caller
    participant Gateway as SIP/Media Gateway
    participant LK as Room Server
    participant Worker as Agent Worker (crashed)
    participant Monitor as Supervisor
    participant Human as Service Desk (PSTN)

    Caller->>Gateway: Media stream (RTP)
    Gateway->>LK: Forward media (WebRTC)
    LK->>Worker: Forward audio
    Worker-->>LK: Return audio
    Note over Worker: Process crashes (OOM / unhandled exception)
    LK->>Monitor: participant.disconnected event
    Note over Monitor: Caller still present, agent absent

    alt Transfer to human
        Monitor->>Gateway: SIP REFER
        Gateway->>Human: Dial service desk
        Caller->>Human: Connected
    else Respawn (no human available)
        Monitor->>LK: Dispatch replacement worker
        LK->>Gateway: New worker joins
        Gateway->>Caller: "Apologies, one moment - reconnecting you"
    end
```

**What happens to each part of the call:**

- **Media** - the caller's RTP keeps flowing to the gateway and room server; the room is owned by infrastructure, not the worker process. The caller hears silence because nothing is being sent back, not because the connection dropped.
- **Room** - stays open as long as the caller (via the gateway) is still connected.
- **Recording** - egress is a separate process attached to the room, not something the agent owns, by design. The caller's audio track is intact regardless of when the agent crashed; only the agent's track stops at the crash timestamp.
- **Webhook** - the crashed process can't send it. This has to be someone else's job.

**Mitigation - supervisor/watcher pattern:**

1. The room server treats a `participant_disconnected` event where the caller side is still present as a first-class signal, not just a log line.
2. An independent, lightweight supervisor service consumes that event and picks one of two paths within a couple of seconds: transfer the caller out via SIP `REFER` to the configured service-desk number (safer default), or dispatch a replacement worker into the same room if no human path is configured.
3. If neither succeeds, the supervisor terminates the room itself, pulls whatever partial recording/transcript exists, and sends the webhook with an explicit `status: agent_crashed` flag - so the dealership platform and on-call both know to look closer, instead of the call silently vanishing from the record.
4. **What I'd build beyond the minimum**: periodic checkpointing of conversation state (last few turns, current booking-flow step) to a fast store like Redis, so a respawned worker can say "let's pick up where we left off" instead of restarting cold. For a first version, though, fail-safe-to-transfer is the right default - a clean handoff to a human beats a silent restart that might repeat questions the caller already answered.

---

## 6. Latency Optimizations

Voice interaction needs round-trip latency under roughly 1.0s, ideally closer to 600ms, or callers start talking over the agent.

**Illustrative first-word budget:**
```
SIP setup (~150ms) → WebRTC connect (~100ms) → worker join (~150ms) → greeting TTS (~200ms)  ≈ 600ms total
```
These are illustrative targets, not measured numbers - the real budget should be pinned down with production tracing per stage once the stack is chosen.

**Where the time actually goes, and how to claw it back:**

1. **Dispatch/join latency.** Cold-starting a process and standing up a WebRTC connection can easily cost 1–2 seconds on its own. Fix: keep a warm pool of pre-connected, model-loaded workers idle and ready to bind to a live room in well under 100ms, instead of spawning fresh per call. Pair this with early media (`183 Session Progress`) so ICE negotiation starts before the call is formally answered.
2. **First-response generation latency (STT → LLM → TTS → audio out).** Fix: stream tokens from the LLM straight into the TTS engine rather than waiting for a full sentence; use a fast/low-latency model with a cached system prompt; use a TTS provider that streams audio in small chunks rather than waiting on the full clip. A quick pre-rendered filler ("thanks for calling, one moment") while the real pipeline spins up buys real, felt latency for free.
3. **VAD end-of-speech wait.** Fixed silence thresholds (400–600ms) either cut callers off or make the agent feel sluggish. Fix: pair a neural VAD with a lightweight semantic check - shorten the wait after what sounds like a complete sentence, keep it longer after something that trails off mid-thought.

Beyond these three, it's worth measuring SIP/carrier setup latency, room+dispatch latency, and STT-first-partial-to-TTS-first-audio latency as separate numbers in production - they have different owners and different fixes, and lumping them into one "answer latency" metric hides which lever actually needs pulling.