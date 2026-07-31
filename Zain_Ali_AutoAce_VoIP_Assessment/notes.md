# Assessment Notes & Reflections

## 1. Time Spent Breakdown

- **Part 1 — Call Path Design**: ~75 minutes (architecture layout, diagram mapping, multi-tenant state planning, and latency analysis).
- **Part 2 — Production Incidents**: ~45 minutes (root-cause ranking, SIP packet tracing logic, and mitigation strategies).
- **Part 3 — Asynchronous Python Implementation**: ~60 minutes (writing the state machine, mock database connectors, error handlers, and verification tests).
- **Total Time**: **~3 hours**.

---

## 2. Core Assumptions

1. **E.164 Phone Numbers**: We assume that all incoming dialed numbers (DIDs) and caller IDs are strictly E.164-compliant strings. This simplifies routing queries.
2. **Back-to-Back User Agent (B2BUA)**: We assumed the LiveKit SIP Gateway acts as a B2BUA, handling all WebRTC media mapping internally and shielding the Python call worker from raw SIP renegotiations.
3. **Idempotency Header**: For Part 2 Scenario C, we assumed the Dealership API platform could be modified to accept an `Idempotency-Key` or uniquely index the database table against `call_id` to block duplicate insertions.

---

## 3. What I'd Build / Do with More Time

If given more time and resources, I would focus on the following production-grade enhancements:

1. **Real-time Latency Profiling (OpenTelemetry)**:
   - Integrate OpenTelemetry spans into the Python worker. We need exact trace breakdowns:
     - `vad.speech_detected` -> `stt.transcription_received` (STT processing duration)
     - `stt.transcription_received` -> `llm.first_token_received` (LLM Time-to-First-Token)
     - `llm.first_token_received` -> `tts.first_audio_chunk_played` (TTS synthesis duration)
   - Export these metrics to Datadog or Prometheus to track the P95 / P99 turnaround times on caller speech.

2. **Distributed Idempotency Layer**:
   - Build a Redis-based distributed lock and idempotency caching middleware for the Dealership Booking APIs. This ensures that even under rapid retries, double bookings are blocked before touching database writes.

3. **Dynamic Hot-Standby Worker Scaling**:
   - Set up an automated scaling controller that keeps a buffer pool of pre-warmed agent processes running on Kubernetes nodes based on the incoming call rate of the SIP gateway, keeping cold starts under 100ms.

4. **Integration Tests with LiveKit Egress**:
   - Implement integration testing that records actual audio streams and asserts recording quality, checking if the post-call webhooks contain valid S3/GCS download URLs for call recordings.
