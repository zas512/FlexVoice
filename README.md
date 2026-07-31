# AutoAce — VoIP / Realtime Voice Assessment

Thanks for taking the time. This is a short take-home so you can see the kind of work we do, and we can see how you think about production voice systems.

**Expected time:** ~3–5 hours. No hard deadline — quality over speed. If you’re blocked, email bbunch@autoace.ai.

**What we care about:** production judgment, clear reasoning under failure, and clean Python for long-lived call workers. You do **not** need LiveKit, Telnyx, or paid cloud accounts for this assessment.

---

## Context (fictionalized, close to what we run)

AutoAce answers inbound service calls for car dealerships.

Simplified path:

```
Caller (PSTN)
  → SIP provider (e.g. Telnyx)
  → Media / SIP gateway (e.g. LiveKit SIP)
  → Room created + agent worker dispatched
  → AI voice agent talks, may call tools (lookup customer, book appointment)
  → Optional cold/warm transfer to a human advisor
  → Call ends → recording + transcript + summary
  → Post-call webhook into our dealership platform (read-model)
```

Multi-tenant: dialed number maps to a dealership + agent persona. Voice service is source of truth for call data; the platform only learns via webhook.

---

## What to submit

Create a folder named:

`{YourName}_AutoAce_VoIP_Assessment`

Include:

1. `part1_design.md` — Part 1 answers  
2. `part2_incidents.md` — Part 2 answers  
3. `part3/` — your Part 3 code (see `part3/README.md`)  
4. `notes.md` (optional) — time spent, assumptions, anything you’d do with more time  

Reply to the outreach email with a link (Google Drive, GitHub, zip — whatever is easiest).

---

## Part 1 — Call path design (~60–90 min)

Write a design for **inbound AI service booking** for one dealership.

### Requirements

- Caller dials a dealership DID  
- Correct agent persona answers within a tight latency budget  
- Agent can look up a customer and book a service appointment via HTTP tools  
- If the caller asks for a human, or booking fails twice, transfer to the service desk  
- After hangup: durable recording + transcript, then notify the platform via webhook  
- Two dealerships must not share call state or recordings  

### Answer these in `part1_design.md`

1. **Components** — boxes and arrows from PSTN → post-call webhook. Name protocols where it matters (SIP, WebRTC, HTTP).  
2. **Identity & routing** — how dialed number → dealership/persona; what you store.  
3. **Call lifecycle states** — states from “invite received” through “webhook delivered” (or failed). Include transfer.  
4. **Failure modes** — at least **5** realistic failures and how the system should behave (caller experience + what you log/alert).  
5. **Worker crash mid-call** — agent process dies while the caller is still on the line. What happens to media, room, recording, webhook? What would you build?  
6. **Latency** — where time is spent answering the first word; 2–3 concrete ways you’d keep answer latency low.  

Diagrams welcome (ASCII/Mermaid fine). Prefer specificity over buzzwords.

---

## Part 2 — Production incidents (~45–60 min)

For each scenario in `part2_incidents.md`, write:

- **Likely causes** (ranked)  
- **How you’d confirm** (signals, logs, metrics, SIP traces — be concrete)  
- **Immediate mitigation**  
- **Lasting fix**  

### Scenario A — One-way audio

Dealership reports: “Caller hears the AI, but the AI never hears the caller.” Started after a SIP trunk change. ~30% of inbound calls.

### Scenario B — Agent never joins

SIP call connects (caller hears ringtone then silence or early media). LiveKit room is created. No agent speech. Happens more when an engineer is running a local worker against the same LiveKit project.

### Scenario C — Duplicate bookings

Platform shows two identical appointments for one call. Call recording exists once. Webhook logs show two POSTs with the same `call_id` ~2s apart (one 200, one timeout→retry).

---

## Part 3 — Coding (~90–120 min)

See **`part3/README.md`**. Implement a small async Python call-session module with tests. No external APIs required.

---

## Constraints

- Use your own words and judgment. If you use AI tools, you still need to understand and defend every decision in a later interview.  
- Don’t spend time on a polished UI, Docker, or provisioning real SIP trunks.  
- If something is ambiguous, state your assumption and move on.

Looking forward to what you put together —  
Bradley / AutoAce
