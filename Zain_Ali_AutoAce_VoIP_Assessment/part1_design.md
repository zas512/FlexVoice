# Part 1 — Call Path Design (Inbound AI Service Booking)

This document outlines the end-to-end design for an inbound AI service advisor call path, serving auto dealerships under a multi-tenant model.

---

## 1. Components & Call Flow Diagram

The diagram below details the path from a Caller's PSTN connection to the post-call webhook.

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
    
    subgraph Worker Layer (Multi-Tenant Isolated)
        Agent_Worker[Agent Call Worker - Python]
        VAD[Silero VAD]
        STT[AssemblyAI / Deepgram]
        LLM[Gemini 2.5 Flash / Medium]
        TTS[ElevenLabs]
    end
    
    subgraph Platform & Backend Layer
        Dealership_API[Dealership API - Customer/Booking]
        Webhook_Receiver[Dealership Platform Webhook Receiver]
        S3_Recordings[Durable Storage - S3 / GCS]
    end

    %% Flow connections
    Caller -->|E.164 Dialing| Telnyx
    Telnyx -->|SIP INVITE / SDP - UDP/5060| LK_SIP
    LK_SIP -->|Create Room + Token| LK_Server
    LK_Server -->|Websocket Event: room.created| Agent_Orch
    Agent_Orch -->|Dispatch Job| Agent_Worker
    Agent_Worker -->|Join Room - WebRTC SDP Offer/Answer| LK_Server
    
    %% Media and Loop
    LK_Server <-->|RTP Audio Stream - WebRTC/UDP| Agent_Worker
    
    %% Agent internal processing loop
    Agent_Worker -->|1. Raw Audio| VAD
    VAD -->|2. Speech Boundaries| STT
    STT -->|3. Transcribed Text| LLM
    LLM -->|4. Response Text| TTS
    TTS -->|5. Synthesized Audio| Agent_Worker
    
    %% API Interactions
    LLM -->|HTTP GET/POST / JSON| Dealership_API
    
    %% Post-call processing
    LK_Server -->|Egress RTP Recording| S3_Recordings
    Agent_Worker -->|On Hangup: Save Call Data| Webhook_Receiver
```

### Component Details & Protocols
1. **PSTN to SIP Trunk (Telnyx)**: The caller dials an E.164 formatted telephone number (e.g., `+18005550199`). The call traverses the public switched telephone network (PSTN) and enters the SIP carrier network.
2. **SIP Trunk to LiveKit SIP Gateway**:
   - Telnyx sends a `SIP INVITE` request with Session Description Protocol (SDP) payload over UDP/TCP (typically port 5060 for SIP and 10000-20000 for RTP media) to the LiveKit SIP Gateway.
   - The SIP Gateway acts as a Back-to-Back User Agent (B2BUA) and translates incoming SIP signaling and RTP audio streams into WebRTC-compatible protocols.
3. **LiveKit SIP Gateway to LiveKit Server**:
   - The SIP Gateway authenticates the call and requests the LiveKit Server to create a unique WebRTC room (typically using the call's unique SIP identifier as the room name).
   - Once the room is created, the LiveKit Server fires a `room.created` webhook or triggers the agent dispatch framework.
4. **Agent Dispatcher to Agent Worker**:
   - The dispatcher schedules an agent worker from a pool of running processes to join the WebRTC room.
   - The worker joins using a generated token, initiating the WebRTC peer connection (SDP Offer/Answer exchange) and subscribing to the incoming audio track.
5. **Worker Internal Pipeline**:
   - **VAD (Voice Activity Detection)**: Processes raw PCM audio chunks via a Silero VAD model to detect start and end of speech.
   - **STT (Speech-to-Text)**: Streams audio segments to AssemblyAI or Deepgram over WebSockets to generate text transcripts.
   - **LLM (Language Model)**: Receives transcribed text and determines next action or response.
   - **TTS (Text-to-Speech)**: ElevenLabs generates natural-sounding speech from text.
6. **Dealership API & Webhook**:
   - HTTP tools are invoked by the LLM to access the database (e.g., look up customers, book appointments).
   - Upon call termination, a webhook transmits the metadata (duration, call status, recording URL, and full transcript) to the dealership platform.

---

## 2. Identity & Routing

To map an incoming dialed number (DID) to a specific dealership and persona, the system maintains a database configuration mapping table.

### Data Model (Relational Schema)

We store these relationships in a centralized database (e.g., PostgreSQL):

```sql
CREATE TABLE dealerships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE agent_personas (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dealership_id UUID REFERENCES dealerships(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    system_prompt TEXT NOT NULL,
    voice_id VARCHAR(100) NOT NULL, -- e.g. ElevenLabs Voice ID
    greeting_message TEXT NOT NULL,
    transfer_destination VARCHAR(20) NOT NULL -- E.164 Service Desk Number
);

CREATE TABLE incoming_numbers (
    did VARCHAR(20) PRIMARY KEY, -- E.164 format (e.g., '+18005550199')
    dealership_id UUID REFERENCES dealerships(id) ON DELETE CASCADE,
    persona_id UUID REFERENCES agent_personas(id) ON DELETE CASCADE,
    is_active BOOLEAN DEFAULT TRUE
);
```

### Routing Logic Flow
1. **Inbound Call Received**: The SIP INVITE contains the dialed number in the `To` header (e.g., `sip:+18005550199@sip.livekit.cloud`).
2. **Lookup Config**: The SIP Gateway or a lightweight routing worker performs a database lookup on the `incoming_numbers` table using the dialed number.
3. **Room Metadata Injection**:
   - The gateway joins the room and sets the **Room Metadata** as a JSON string containing the context:
     ```json
     {
       "dealership_id": "84a7e9b0-...",
       "dealership_name": "Toyota of Bellevue",
       "persona_id": "c1a2b3c4-...",
       "voice_id": "cgSgspJ2msm6clMCkdW9",
       "system_prompt": "...",
       "greeting_message": "Hi, thanks for calling Toyota of Bellevue...",
       "transfer_destination": "+18005550123"
     }
     ```
4. **Worker Configuration**: When the Agent Worker process is dispatched and joins the room, it reads the Room Metadata. It dynamically configures its LLM system prompt, TTS voice ID, and greeting instructions based on this metadata, ensuring strict isolation between tenants.

---

## 3. Call Lifecycle States

The call lifecycle progresses through the following states. Each state transition is validated and recorded.

```mermaid
stateDiagram-v2
    [*] --> InviteReceived : SIP INVITE from SIP Trunk
    InviteReceived --> Ringing : SIP 180 Ringing / Gateway creates room
    Ringing --> Connected : SIP 200 OK / WebRTC handshakes complete
    Connected --> Active : Greeting spoken / VAD loop active
    
    state Active {
        [*] --> Conversing
        Conversing --> CustomerLookup : LLM calls lookup_customer
        CustomerLookup --> Conversing
        Conversing --> BookingAppointment : LLM calls book_appointment
        BookingAppointment --> Conversing
    }
    
    Active --> Transferring : Caller requested human OR 2x Booking Failures
    Active --> Disconnecting : Caller hangs up / Session complete
    
    Transferring --> Disconnecting : SIP REFER sent & confirmed
    Disconnecting --> PostProcessing : WebRTC closed / Media Egress finished
    PostProcessing --> WebhookDelivered : Webhook sent to Dealership API
    PostProcessing --> WebhookFailed : Retries exhausted
    
    WebhookDelivered --> [*]
    WebhookFailed --> [*]
```

### Lifecycle State Descriptions
- **`InviteReceived`**: SIP Gateway receives the INVITE request.
- **`Ringing`**: Gateway responds with `180 Ringing` (sending early media ringback to the caller). The room is initialized.
- **`Connected`**: WebRTC connection established between the caller and the LiveKit Server. SIP Gateway returns `200 OK`.
- **`Active`**: Call worker joins, starts the audio stream, and speaks the dynamic greeting message.
- **`Transferring`**: Triggered when a call transfer is requested. Media tracks are muted, and a SIP `REFER` message is dispatched to the SIP trunk provider.
- **`Disconnecting`**: SIP `BYE` received or sent. The room is closed, and WebRTC channels are torn down.
- **`PostProcessing`**: Session files (recording, transcript, log events) are gathered, and the recording is processed.
- **`WebhookDelivered`**: Post-call data successfully transmitted to the dealership platform (receives HTTP `200 OK`).
- **`WebhookFailed`**: Platform webhook failed to respond after retries (sent to a Dead Letter Queue (DLQ) for alerting and manual intervention).

---

## 4. Failure Modes & System Behavior

| Failure Mode | Detection Signal | Caller Experience | System Logging & Alerting |
| :--- | :--- | :--- | :--- |
| **1. STT / TTS API Outage** | Websocket disconnection or `5xx` responses from voice API providers. | The agent falls silent. After a 5-second silence timeout, the SIP gateway falls back to playing a pre-recorded audio file and transfers the call. | **Log**: `ERROR` with exception stack trace.<br>**Alert**: PagerDuty trigger if voice API error rate > 2% over a 5-min window. |
| **2. Dealership API Timeout (Booking/Lookup)** | HTTP Client timeout (e.g., `ConnectTimeout` or `ReadTimeout` > 5 seconds). | The agent says: *"I'm having trouble accessing our booking system right now, but I can transfer you directly to the service desk to finish your booking."* and transfers the call. | **Log**: `WARNING` detailing endpoint, timeout threshold, and `call_id`. Logged to CRM platform metrics. |
| **3. WebRTC ICE Candidate Failure** | LiveKit connection state transitions to `failed` or `disconnected`. | Caller hears silence or static, and the call is terminated or dropped. | **Log**: `ERROR` with ICE connection details and peer IP address. Metrics increment `webrtc.ice.failures`. |
| **4. SIP Signaling / Media Mismatch** | SIP gateway receives a `488 Not Acceptable Here` or no RTP audio is received for 10 seconds. | Call fails to connect or drops immediately after answering with a busy signal. | **Log**: SIP trace captured and logged to Datadog/Splunk. Alert triggered if SIP response codes `4xx` or `5xx` exceed a threshold. |
| **5. Database Unique Constraint / Race Condition (Double Booking)** | Database returns a SQLSTATE `23505` (Unique Violation) during booking. | Agent says: *"It looks like that time slot was just taken. Let me look for another slot or transfer you to our scheduler."* | **Log**: `INFO` of booking conflict. Metrics record `booking.conflict` and increment retry counter. |

---

## 5. Worker Crash Mid-Call

If the Python agent worker process crashes or is killed (e.g., OOM, unhandled exception, node eviction) while the caller is still on the line, the system must recover gracefully without dropping the caller.

```mermaid
sequenceDiagram
    autonumber
    actor Caller
    participant Gateway as SIP/Media Gateway
    participant LK as LiveKit Server
    participant Worker as Agent Worker (Crashed)
    participant Monitor as Agent Monitor / Supervisor
    participant Human as Service Desk (PSTN)

    Caller->>Gateway: Media Stream (RTP)
    Gateway->>LK: Forward Media (WebRTC)
    LK->>Worker: Forward Audio
    Worker-->>LK: Return Audio
    Note over Worker: Python process crashes (OOM/segfault)
    LK->>Monitor: Webhook / Event (participant.disconnected)
    Note over Monitor: Detection: Heartbeat / Websocket closed
    
    alt Fallback: Graceful SIP Transfer (Active Routing)
        Monitor->>Gateway: Send Transfer Command (SIP REFER)
        Gateway->>Caller: Send SIP REFER (Service Desk)
        Gateway->>Human: Dial Service Desk
        Caller->>Human: Connected to Service Desk Advisor
    else Fallback: Room Re-route (If no human available)
        Monitor->>LK: Dispatch New Agent Worker
        LK->>Gateway: Connect New Worker
        Gateway->>Caller: Audio: "Apologies, I had a connection issue. How can I help?"
    end
```

### What happens to the Call State?
- **Media (RTP)**: The RTP media stream from the caller continues flowing to the SIP Gateway and LiveKit Server. The caller hears silence because no audio is sent back from the crashed worker.
- **Room**: The LiveKit room remains active because the SIP gateway (the caller) is still connected.
- **Recording**: The recording of the caller's audio track remains intact. The agent's audio track recording is terminated at the crash timestamp.
- **Webhook**: Because the worker process crashed, it cannot send the post-call webhook. The orchestrator must handle this cleanup.

### Mitigation Architecture
To prevent orphaned calls and lost data, we implement a **Supervisor/Watcher Pattern**:
1. **Agent Heartbeats**: The LiveKit server monitors the WebRTC connection state. If the agent worker disconnects abruptly, the LiveKit server emits a `participant_disconnected` webhook event.
2. **Orchestrator Cleanup Daemon**: An independent, lightweight monitoring service receives these events. If the caller is still in the room but the agent has disconnected:
   - It issues a command to the SIP Gateway to initiate a **SIP REFER` transfer to the backup human service desk number configured in the Room Metadata.
   - The caller is seamlessly redirected to a human, saying: *"Connecting you to our team..."* via an automated announcement played by the SIP Gateway.
   - If the call cannot be transferred, the monitoring service terminates the room, retrieves the partial recording, and dispatches the post-call webhook with the status set to `AGENT_CRASHED` and includes the partial transcript.

---

## 6. Latency Optimizations

Voice interaction requires a turnaround time (Round Trip Latency) of **< 1.0 seconds** (ideally **< 600ms**) to prevent callers from interrupting or feeling uncomfortable. 

### Latency Budget Breakdown (First Word Response)
```
[SIP Setup: ~150ms] ──> [WebRTC Connect: ~100ms] ──> [Worker Join: ~150ms] ──> [Greeting TTS: ~200ms] = Total: ~600ms
```

### Critical Latency Stages & Mitigation Strategies

1. **Agent Worker Dispatch & Join Latency (SIP Invite to Agent Answer)**:
   - *Problem*: Spawning a new Python process and establishing a WebRTC PeerConnection takes 1.0–2.0 seconds.
   - *Mitigation (Pre-Warming)*: Maintain a hot pool of pre-warmed agent processes. Keep these workers connected to a dummy room or idle loop with VAD and model weights loaded in memory. When a call arrives, transfer the connection socket or bind the worker to the live room instantly (< 50ms).
   - *Pre-connecting Media*: Start WebRTC ICE negotiation immediately upon receiving the SIP `INVITE` (using early media `183 Session Progress` to stream ringback), rather than waiting for a `200 OK` connect signal.

2. **First-Response Generation Latency (STT -> LLM -> TTS -> Audio Out)**:
   - *Problem*: LLMs take time to complete inference (Time to First Token). TTS models take time to synthesize audio (audio chunking).
   - *Mitigation (LLM & TTS Streaming)*:
     - Stream LLM tokens to the TTS engine as they are generated, rather than waiting for the entire sentence to complete.
     - Use a fast, low-latency LLM (such as Gemini 2.5 Flash) with cached system prompts.
     - Use a low-latency chunked TTS service (e.g. ElevenLabs Flash) that returns raw audio buffers in 20ms chunks.
     - Play a pre-rendered, generic greeting instantly (e.g., *"Hi, thank you for calling... Please hold one second while I retrieve your details."*) while the worker performs database lookups or initiates the LLM session.

3. **Voice Activity Detection (VAD) Wait Times**:
   - *Problem*: Traditional VAD systems wait for 400ms–600ms of silence to confirm the caller has finished speaking.
   - *Mitigation (Adaptive Silence Thresholds)*: Use a neural VAD (like Silero) combined with a semantic model. If the caller says a complete sentence (e.g., *"Yes, please"*), cut the silence timeout down to 250ms. If the sentence is incomplete (e.g., *"I would like to..."*), keep the threshold at 500ms to allow them to think.
