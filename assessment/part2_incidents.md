# Part 2 - Production Incidents

This document outlines the analysis, confirmation procedures, short-term mitigations, and long-term resolutions for the three production incident scenarios.

---

## Scenario A - One-way audio

**Problem:** "Caller hears the AI, but the AI never hears the caller." Occurs on ~30% of inbound calls and started immediately after a SIP trunk provider change.

### 1. Likely Causes (Ranked)

1. **NAT / Firewall Port Mismatch (Asymmetrical NAT / UDP Blocking)**:
   The new SIP trunk provider is routing inbound RTP audio packets over a UDP port range that is blocked or restricted by the media gateway's firewalls or security groups, whereas the outbound audio (AI to caller) is allowed.
2. **Symmetric RTP Setup / Firewall Hole Punching Failure**:
   The media gateway expects incoming RTP media to arrive from the exact IP and port listed in the SDP (Session Description Protocol) offer. The new SIP carrier might be sending RTP from a different port than negotiation suggested. Without Symmetric RTP enabled, the gateway ignores these packets.
3. **SDP Connection Line (`c=`) IP Address Mismatch**:
   The SIP carrier is sending an internal or private IP address (e.g., `10.x.x.x` or `192.168.x.x`) in the SDP connection information field (`c=IN IP4 <ip>`) instead of their public gateway IP, causing the media server to send or expect media to/from an unroutable address.

### 2. How to Confirm

- **SIP Packet Capture (PCAP)**:
  Perform a packet capture on the LiveKit SIP Gateway interface using `tcpdump` or Wireshark. Inspect the SDP parameters of the incoming `SIP INVITE` and the subsequent `200 OK`.
  - Look at the `c=` line (e.g., `c=IN IP4 192.168.1.50` indicating a private IP leak).
  - Look at the media line `m=audio <port> RTP/AVP ...` to check negotiated ports.
- **RTP Stream Analysis**:
  Analyze the flow of RTP packets in the capture. If you see thousands of RTP packets flowing *out* of the gateway (SSRC A) but zero packets flowing *in* from the trunk carrier (SSRC B) on the negotiated port, it confirms media blockage.
- **LiveKit Server Metrics**:
  Query the Prometheus/Grafana metrics for the room. Verify if `track_source` for the caller's audio track has `bytes_received = 0` while `bytes_sent` is active.

### 3. Immediate Mitigation

1. **Enable Symmetric RTP**:
   Force the LiveKit SIP Gateway / media engine to ignore the IP/port specified in the incoming SDP and instead bind to the source IP and port of the first received RTP packet.
2. **Open RTP Port Ranges**:
   Temporarily widen the ingress security group rules on the media gateways (e.g., AWS Security Group UDP ports `10000-20000`) to match the new carrier's port allocation.

### 4. Lasting Fix

- **Implement ICE and TURN/STUN**:
  Configure STUN/TURN on the gateway side, and request the SIP carrier to utilize STUN to ensure public IP resolution on all SDP payloads.
- **SIP Carrier Configuration Audit**:
  Coordinate with the new SIP trunk carrier to standardize their UDP RTP media ports and restrict them to a specific CIDR block. Configure security group rules to explicitly allow ingress RTP traffic from the carrier's media gateway IP range.
- **SIP Health Checking**:
  Deploy an automated dialer (e.g., a SIP Options ping or automated SIP test caller) to run periodic call loopback tests (sending audio back and forth) to immediately catch media failures.

---

## Scenario B - Agent never joins

**Problem:** SIP call connects (caller hears ringtone, then silence/early media). LiveKit room is created, but there is no agent speech. The problem occurs more frequently when developers are running local workers against the same LiveKit project/credentials.

### 1. Likely Causes (Ranked)

1. **Local Agent Job Hijack**:
   A developer is running an agent worker locally (e.g., `python src/livekit_agent.py dev` or using production API keys). The LiveKit Server dispatches the new room session to the developer's local worker instead of the production Kubernetes/ECS worker pool. The developer's machine cannot establish WebRTC media channels because of local firewalls, resulting in silence.
2. **Worker Pool Exhaustion (No Capacity)**:
   The production agent worker pool is at maximum capacity, or workers are locked in deadlocks. LiveKit puts the dispatch request in a queue, but no worker picks it up.
3. **Agent Startup Crash / Pre-warm Failure**:
   The agent worker crashes immediately after receiving the dispatch job during initialization (e.g., failed to load VAD model, failed to parse environment variables, or ran out of memory).

**Root cause behind cause #1:** the local worker being dispatchable in the first place means it's authenticated against the *same* LiveKit project/credentials as production. The hijack is the symptom; a developer's machine holding valid production-scoped API keys is the underlying condition that makes it possible. Any fix that only stops this one incident (killing the local process) without addressing that condition will recur the next time someone runs a worker locally for a quick test.

It's also worth distinguishing two different failure shapes under cause #1, since they point to different follow-up checks: the local worker can either (a) accept the job and then fail to establish media - the case described here - or (b) simply be reachable/registered and "steal" capacity away from a production worker that would otherwise have picked up the job, leaving it stuck in the dispatch queue with no worker at all. Both look like "no agent speech" to the caller, but (a) shows an agent participant that joined and went silent, while (b) shows no agent participant joining at all - worth checking which one actually happened before assuming the fix is the same.

### 2. How to Confirm

- **LiveKit Dashboard / API Inspector**:
  Call `ListParticipants` or inspect the LiveKit Room. Look at the agent participant's metadata. Check the **IP address** and **Worker ID** of the agent participant that accepted the job. A developer's residential/office IP address or local hostname confirms a hijack.
- **Agent Orchestrator Dispatch Logs**:
  Filter LiveKit Server logs for `job_dispatched` and `job_accepted` events. Inspect the `worker_id` and trace if the connection was closed with a timeout or error.
- **Worker Crash Logs**:
  Review Datadog/Sentry logs for unhandled Python exceptions (e.g., `ModuleNotFoundError`, `OSError: silero_vad.onnx not found`) occurring during the pre-warm/startup phase.

### 3. Immediate Mitigation

1. **Rotate LiveKit API Secrets**:
   Immediately revoke the shared developer API key in the LiveKit control panel. This disconnects all local developers and forces the dispatch queue to only route to production servers.
2. **Kill local developer sessions**:
   Manually terminate the room session via the CLI/API or force-restart the LiveKit server connection pool.

### 4. Lasting Fix

- **Environment Segregation**:
  Strictly isolate development, staging, and production environments. Implement separate LiveKit projects with distinct API credentials (`LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET`) for developers. Developers should *never* have access to production LiveKit credentials.
- **LiveKit Sandbox Mode**:
  Ensure developers run a local LiveKit server (`.\livekit-server.exe --dev` or docker) on localhost instead of connecting to a remote staging or production cluster.
- **Agent Auto-Scaling & Health Checks**:
  Configure horizontal autoscaling for the production agent worker pool based on CPU utilization and active job count. Implement a health endpoint (`/healthz`) to automatically terminate unhealthy worker instances.

---

## Scenario C - Duplicate bookings

**Problem:** The platform shows two identical appointments booked for a single call. The call recording exists only once. Webhook logs show two HTTP `POST` requests with the same `call_id` sent ~2 seconds apart (one returned HTTP 200, the other timed out and retried).

### 1. Likely Causes (Ranked)

1. **Call Worker Network Timeout & Lack of Idempotency on Platform**:
   The call worker initiated a booking request via HTTP POST. The dealership platform processed the booking successfully but took slightly longer than the worker's HTTP client timeout threshold (e.g., 2.0s). The call worker timed out, assumed failure, and retried the request. Because the platform's booking endpoint is not idempotent, it created a second appointment.
2. **Double Webhook Dispatch by LiveKit Server**:
   If the post-call webhook receiver is slow to respond, the webhook dispatcher (LiveKit / Gateway) retries the webhook. If the webhook processor performs the database write directly without checking for duplicates, it duplicates the event.
3. **Race Condition in Call Worker Async Task**:
   A retry or double-fire event inside the Python worker code (e.g., due to an duplicate event listener or concurrent execution of the booking tool task).

**A note on cause #1:** it's worth being precise that this isn't necessarily the platform being slow or unhealthy - a request that eventually returns 200 in, say, 2.3 seconds isn't a broken server, it's a client timeout budget (2.0s) that was simply too tight for that request. The confirmation logs below (first request's client-side timeout vs. its actual server-side completion time) should make clear which story it is, since "the platform was slow" and "our timeout was too aggressive" call for different owners and different fixes.

### 2. How to Confirm

- **Webhook / Server Access Logs**:
  Inspect the HTTP server logs of the dealership platform booking endpoint. Look for two identical `POST` requests with the exact same payload (timestamps, name, vehicle) and header details. Check the time gap (exactly ~2.0 seconds) and the HTTP status returned (e.g., first request timed out at client level, second request succeeded).
- **Client Logs (Call Worker)**:
  Examine the Python agent logs. Search for `TimeoutError` or `ConnectTimeout` followed by a log message indicating a retry attempt for `book_appointment`.
- **Database Analysis**:
  Query the platform's database. Compare the `created_at` timestamps of the duplicate bookings to confirm they were inserted within seconds of each other.

### 3. Immediate Mitigation

1. **Increase HTTP Client Timeout**:
   Temporarily increase the HTTP client timeout inside the call worker from 2 seconds to 5 or 10 seconds.
2. **Deduplicate Database Records**:
   Run a migration/script on the database to identify duplicate appointments with the same `call_id` or timestamp and clean them up.

### 4. Lasting Fix

Both layers below should ship together, not as alternatives - they protect against different failure windows:

- **Idempotency Keys (API level, e.g. Redis-backed cache)**:
  Modify the booking API on the platform to require an `Idempotency-Key` header (or use the `call_id` + `booking_slot` combination).
  - When a request is received, the platform checks if the idempotency key exists in a cache (e.g., Redis).
  - If it exists, the platform returns the cached response (e.g., HTTP 200 with the existing booking details) without processing the request again.
  - This is fast and catches near-simultaneous retries cleanly, but it's only as reliable as the cache: a cache eviction, TTL expiry, cold restart, or a retry that arrives after the cache entry has aged out will not be caught by this layer alone.
- **Database Constraint (the actual backstop)**:
  Add a unique index/constraint to the database on `(call_id)` or `(call_id, appointment_time)` to block duplicate inserts at the database level, regardless of what happened upstream in the API/cache layer. This is the guarantee that holds even if the idempotency-key cache is bypassed, cleared, or simply never populated (e.g., an old client version that doesn't send the header) - the row either exists once or the insert fails, full stop.
- **Asynchronous Processing**:
  Redesign the booking system to queue booking requests (e.g., via RabbitMQ or SQS). The booking API immediately returns an HTTP 202 Accepted status with a job token, and a background worker processes the queue sequentially, preventing double-processing.