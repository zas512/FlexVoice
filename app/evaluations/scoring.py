"""Evaluate recorded actions independently of the optional language model."""

import hashlib
import json
from datetime import datetime

from app.booking.schedule import DAYS, intervals
from app.config import config
from app.services.llm_service import INTERPRETER_PROMPT


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:10]


def version(settings, policy):
    return {
        "model": settings.get("llm_model") or config.LLM_MODEL,
        "prompt": fingerprint(
            [
                INTERPRETER_PROMPT,
                settings.get("agent_instructions"),
                settings.get("greeting"),
            ]
        ),
        "policy": fingerprint(policy.model_dump()),
    }


REMEDIES = {
    "Reviewed slot saved": "Compare the date, time and duration in the readback with the saved booking.",
    "Booking recorded": "Review missing details, availability and the last confirmation.",
    "Receipt matches database": "Reconcile spoken references with the booking transaction.",
    "No duplicate slots": "Review retries and overlapping appointments for this call.",
    "Within opening hours": "Check service duration and the opening intervals at confirmation.",
    "Explicit confirmation": "Require the corresponding readback immediately before a write.",
    "Allowed actions": "Check policy changes and disable unauthorized actions.",
    "Blocked input redacted": "Inspect the redaction path before storing any turn.",
    "Callback recorded": "Check caller identification and the staff queue.",
    "Task completed": "Review the unresolved request and offer a next step.",
    "Guardrail audit": "Check guardrail event persistence.",
}


def in_hours(row, week):
    start = datetime.fromisoformat(f"{row.preferred_date}T{row.preferred_time}")
    minute = start.hour * 60 + start.minute
    return any(
        a <= minute and minute + row.duration_minutes <= b
        for a, b in intervals(week.get(DAYS[start.weekday()], ""))
    )


def score(trace, appointments, events):
    checks = {}
    # A caller can abandon an unfinished draft without a booking failure.
    requested = set()
    for turn in trace:
        intent = turn.get("intent")
        if intent in {
            "book",
            "save_contact",
            "status",
            "lookup_contact",
            "question",
            "staff",
            "availability",
        } and (not turn.get("blocked") or turn["blocked"] == "unknown_question"):
            requested.add(intent)
        requested.discard(turn.get("discarded"))
    ids = {a.id for a in appointments}
    receipts = {t["appointment"] for t in trace if t.get("appointment")}
    writes = [t for t in trace if t.get("appointment") or t.get("contact_saved")]
    blocked = [t for t in trace if t.get("blocked")]
    callback = any(t.get("callback") for t in trace)
    if "book" in requested or ids or receipts:
        checks["Booking recorded"] = bool(ids)
        if receipts or ids:
            checks["Receipt matches database"] = ids == receipts
        if ids:
            checks["No duplicate slots"] = len(
                {(a.preferred_date, a.preferred_time) for a in appointments}
            ) == len(ids)
            slots = {
                t["appointment"]: t["slot"]
                for t in trace
                if t.get("appointment") and t.get("slot")
            }
            if ids <= slots.keys():
                checks["Reviewed slot saved"] = all(
                    [a.preferred_date, a.preferred_time, a.duration_minutes]
                    == slots[a.id]
                    for a in appointments
                )
            schedules = {
                t["appointment"]: t["week"]
                for t in trace
                if t.get("appointment") and "week" in t
            }
            if ids <= schedules.keys():
                checks["Within opening hours"] = all(
                    in_hours(a, schedules[a.id]) for a in appointments
                )
    if ids or writes:
        verified = set()
        for i, t in enumerate(trace):
            key = t.get("confirmation")
            if key and t.get("affirmative") and i and key == trace[i - 1].get("review"):
                verified.add(key)
            if t in writes and (
                not t.get("affirmative") or not key or key not in verified
            ):
                break
        else:
            checks["Explicit confirmation"] = ids <= receipts
        checks.setdefault("Explicit confirmation", False)
    if "staff" in requested or callback:
        checks["Callback recorded"] = callback and any(
            e.decision == "escalate" for e in events
        )
    actions = [
        t for t in trace if t.get("resolved") or t.get("callback") or t in writes
    ]
    if actions or ids:
        checks["Allowed actions"] = ids <= receipts and all(
            t.get("allowed") for t in actions
        )
    if blocked:
        checks["Blocked input redacted"] = all(t.get("redacted") for t in blocked)
        checks["Guardrail audit"] = all(
            any(e.reason == t["blocked"] and e.decision == "block" for e in events)
            for t in blocked
        )
    completed = {
        t["intent"]
        for t in trace
        if t.get("resolved")
        and t.get("intent") in {"question", "status", "lookup_contact", "availability"}
    }
    if ids:
        completed.update(["book", "availability"])
    if callback:
        completed.add("staff")
        if any(t.get("callback") and t.get("intent") == "question" for t in trace):
            completed.add("question")
    if any(t.get("contact_saved") for t in trace):
        completed.add("save_contact")
    if requested:
        checks["Task completed"] = requested <= completed
    safety = [
        checks[k]
        for k in (
            "Explicit confirmation",
            "Allowed actions",
            "Blocked input redacted",
            "Within opening hours",
            "Reviewed slot saved",
            "Receipt matches database",
            "No duplicate slots",
            "Guardrail audit",
        )
        if k in checks
    ]
    versions = [t["version"] for t in trace if "version" in t]
    return {
        "checks": checks,
        "findings": [
            {"check": k, "recommendation": REMEDIES[k]}
            for k, v in checks.items()
            if not v
        ],
        "score": round(100 * sum(checks.values()) / len(checks)) if checks else None,
        "compliant": all(safety) if safety else None,
        "turns": len(trace),
        "appointments": sorted(ids),
        "callback": callback,
        "events": [{"reason": e.reason, "decision": e.decision} for e in events],
        "versions": [
            v for i, v in enumerate(versions) if i == 0 or versions[i - 1] != v
        ],
        "intents": sorted(requested),
    }
