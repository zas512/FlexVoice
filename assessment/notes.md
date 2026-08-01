# Assessment Notes & Reflections

## 1. Time Spent Breakdown

- **Part 1 — Call Path Design**: ~75 minutes (architecture layout, diagram mapping, multi-tenant state planning, and latency analysis).
- **Part 2 — Production Incidents**: ~45 minutes (root-cause ranking, SIP packet tracing logic, and mitigation strategies).
- **Part 3 — Asynchronous Python Implementation**: ~60 minutes (writing the state machine, mock database connectors, error handlers, and verification tests).
- **Total Time**: **~3 hours**.

---

## 2. Core Assumptions

1. **E.164 phone numbers.** All incoming dialed numbers (DIDs) and caller IDs are assumed to be strictly E.164-compliant strings. This simplifies routing queries and keeps the `incoming_numbers` lookup a straight primary-key match.
2. **Back-to-Back User Agent (B2BUA).** The SIP gateway (e.g. LiveKit SIP) is assumed to act as a B2BUA, handling all WebRTC media mapping internally and shielding the Python call worker from raw SIP renegotiation. Named vendors throughout (Telnyx, Deepgram/AssemblyAI, ElevenLabs) are illustrative of the category, not a hard commitment to those specific providers.
3. **Idempotency on the platform side.** For Part 2, Scenario C, I assumed the Dealership API platform could be modified to accept an `Idempotency-Key` and/or uniquely index its bookings table on `call_id` to block duplicate insertions. Part 3's `deliver_webhook()` implements the client-side half of this fix (never knowingly re-sending after a known success); the server-side half — the actual unique constraint — still needs to be built on the platform and isn't something this take-home can implement directly.
4. **Durable recording ownership.** Recording (egress) is assumed to be owned by the room/infrastructure layer, not the per-call agent process. This is called out deliberately in Part 1, section 5 (worker crash) — it's a hard requirement for surviving a crashed worker, not just a nice-to-have.
5. **Durable Webhook Lifecycle States.** Webhook delivery state transitions (`WEBHOOK_PENDING` -> `WEBHOOK_DELIVERED` / `WEBHOOK_FAILED`) are managed directly on the session state machine. A call transitions to `WEBHOOK_PENDING` only after reaching `ENDED`, ensuring post-call processing and retry logic are explicitly tracked until final acknowledgment.

---

## 3. What I'd Build / Do with More Time

If given more time and resources, I'd focus on the following production-grade enhancements:

1. **Real-time latency profiling (OpenTelemetry).**
   Integrate OpenTelemetry spans into the Python worker to get exact trace breakdowns instead of the illustrative budget in Part 1, section 6:
   - `vad.speech_detected` → `stt.transcription_received` (STT processing duration)
   - `stt.transcription_received` → `llm.first_token_received` (LLM time-to-first-token)
   - `llm.first_token_received` → `tts.first_audio_chunk_played` (TTS synthesis duration)

   Export these to Datadog or Prometheus to track P95/P99 turnaround on caller speech — this is the only way to know which stage of the pipeline actually needs optimizing rather than guessing.

2. **Distributed idempotency layer.**
   Build a Redis-based distributed lock and idempotency cache in front of the Dealership Booking API, so retries are blocked before they ever reach a database write — complementing (not replacing) the DB-level unique constraint from Part 2, Scenario C.

3. **Dynamic hot-standby worker scaling.**
   An automated scaling controller that keeps a buffer of pre-warmed agent processes on Kubernetes nodes, sized against the SIP gateway's live call rate, targeting cold starts under 100ms — this is the single biggest lever on the latency numbers in Part 1, section 6.

4. **Integration tests with real egress.**
   Tests that actually record audio streams and assert on recording quality, and confirm the post-call webhook payload contains a valid, resolvable S3/GCS URL — the current test suite validates the state machine and webhook logic in isolation, but not the real recording pipeline end to end.

5. **Checkpointed conversation state.**
   Periodic checkpointing of conversation state (last few turns, current booking-flow step) to Redis, so a worker respawned after a mid-call crash (Part 1, section 5) can resume instead of restarting cold.

---

## 4. A note on process

These documents (Part 1 and Part 2 in particular) were drafted by me and then refined with AI assistance — tightening structure, filling in detail I'd sketched more loosely, and cross-checking the reasoning held together across sections. The architecture, the incident diagnoses, and the design decisions are mine; I can walk through and defend every part of this in an interview.

---

## 5. Related work

For a sense of how I approach this kind of system in practice, not just on paper: I've built and shipped a similar voice agent — local STT/TTS pipeline (faster-whisper, Piper/ElevenLabs), an LLM-driven conversation flow, and structured order/booking capture over a live telephony path. A working demo is here:

[Voice agent demo (Google Drive)](https://drive.google.com/file/d/1Pk5UIfXhgMI_-T2ZUvCqviy1rxBQ1b-Q/view?usp=sharing)