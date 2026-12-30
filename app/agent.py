import json
import logging
from copy import deepcopy
from datetime import date, time
from time import time as now
from typing import Any
from uuid import uuid4

from app.booking.flow import booking_prompt, clean_phone, normalized_reply
from app.booking.reservations import (
    available_times,
    book_appointment,
    caller_appointments,
    check_appointment_status,
)
from app.booking.schedule import service_for
from app.db.crud import create_call_log, update_call_log
from app.db.database import database_session
from app.evaluations.scoring import version
from app.guardrails import Guardrails, audit
from app.monitoring.metrics import calls_total
from app.services.llm_service import LLMService
from app.services.redis_service import RedisService
from app.services.settings_service import settings_service
from app.tools.company_tools import business_facts
from app.tools.customer_tools import get_customer_info, save_customer_data

logger = logging.getLogger(__name__)


class Blocked(Exception):
    def __init__(
        self,
        reason: str,
        message: str = "I can't help with that request. Please try another business question.",
    ):
        self.reason = reason
        self.message = message


class VoiceAgent:
    """Stateful voice agent. Conversation memory and pending write-actions are stored in
    Redis so they survive across individual Twilio webhook calls."""

    def __init__(
        self,
        *,
        call_sid: str,
        redis_service: RedisService | None = None,
        caller_number: str | None = None,
    ):
        self.end_call = False
        self.review = False
        self.trace: dict[str, Any] = {}
        self.policy = Guardrails()
        self.llm = LLMService()
        self.redis = redis_service or RedisService()
        self.conversation_history: list[dict[str, str]] = []
        self.current_call_sid = call_sid
        self.caller_number = caller_number or ""

    # --- lifecycle -------------------------------------------------------------
    async def initialize_call(self, call_sid: str, caller_number: str):
        self.current_call_sid = call_sid
        self.caller_number = caller_number or ""
        self.conversation_history = await self.redis.get_conversation_history(call_sid)

        calls_total.labels(status="incoming").inc()
        async with database_session() as db:
            await create_call_log(
                db, {"call_sid": call_sid, "caller_number": caller_number}
            )

    # --- conversation ----------------------------------------------------------
    async def get_greeting(self) -> str:
        settings = await settings_service.get(force=True)
        if settings.get("guardrails_unavailable"):
            raise RuntimeError("Voice policy unavailable")
        self.policy = Guardrails.model_validate(settings.get("guardrails", {}))
        if settings.get("greeting"):
            greeting = settings["greeting"]
        else:
            greeting = (
                f"Hi, thanks for calling {settings['company_name']}. I'm "
                f"{settings['agent_name']}, your AI assistant. What can I help you with today?"
            )
        if self.policy.violation(greeting):
            greeting = "Thanks for calling. I'm your AI assistant. How can I help?"
            await audit(self.current_call_sid, "block", "unsafe_greeting")
        await self._append("assistant", greeting)
        return greeting

    def _check_details(self, details):
        if any(
            len(value) > 160 or self.policy.violation(value)
            for value in details.values()
            if value
        ):
            raise Blocked("unsafe_details")

    def _require(self, intent):
        if not self.policy.allows(intent):
            raise Blocked("disabled_" + intent)

    async def process_input(
        self, user_input: str, *, started_at: float | None = None
    ) -> str:
        self.end_call = self.review = False
        speech = (user_input or "").strip()
        settings = await settings_service.get(force=True)
        if settings.get("guardrails_unavailable"):
            self.end_call = True
            await audit(self.current_call_sid, "block", "policy_unavailable")
            return "I can't process requests right now. Please call back later."
        self.policy = policy = Guardrails.model_validate(settings.get("guardrails", {}))
        self.trace = {"version": version(settings, self.policy)}
        self.conversation_history = history = await self.redis.get_conversation_history(
            self.current_call_sid, last_n=0
        )
        failures = 0
        for message in reversed(history):
            if message["role"] == "assistant":
                if not message.get("failure"):
                    break
                failures += 1
        reason = ""
        if started_at is not None and now() - started_at >= policy.max_minutes * 60:
            reason = "duration_limit"
        elif sum(m["role"] == "user" for m in history) >= policy.max_turns:
            reason = "turn_limit"
        elif failures >= policy.max_failures:
            reason = "failure_limit"
        if reason:
            self.end_call = True
            await audit(self.current_call_sid, "block", reason)
            return "We've reached the call limit. Please call again for more help. Goodbye."

        try:
            if not speech:
                raise Blocked(
                    "silence", "I didn't catch that. Could you please repeat?"
                )
            if len(speech) > 1500:
                raise Blocked("input_length", "Please make a shorter request.")
            if violation := policy.violation(speech):
                raise Blocked(
                    violation,
                    "Please avoid sensitive information and stick to business requests.",
                )
            draft = await self.redis.get_pending_action(self.current_call_sid) or {}
            response = await self._handle_turn(speech, history, draft, settings)
            if policy.violation(response):
                raise Blocked("unsafe_response")
        except Blocked as exc:
            reason = exc.reason
            self.trace["blocked"] = reason
            self.trace.pop("resolved", None)
            self.trace.pop("review", None)
            self.review = False
            response = exc.message
            speech = "[redacted]"
            await audit(self.current_call_sid, "block", reason)
            if failures + 1 >= policy.max_failures:
                self.end_call = True
                await audit(self.current_call_sid, "block", "failure_limit")
                response = "I'm unable to help further. Please contact the front desk. Goodbye."
        if self.trace.get("appointment"):
            self.trace["week"] = settings["weekly_hours"]
        self.trace["allowed"] = self.policy.allows(self.trace.get("intent", ""))
        self.trace["redacted"] = speech == "[redacted]"
        await self._append("user", speech)
        await self._append("assistant", response, failure=bool(reason))
        await self._update_call_log()
        return response

    async def _handle_turn(self, speech, history, draft, settings):
        expected = deepcopy(draft)
        reply = normalized_reply(speech)
        confirmations = {
            "yes",
            "yeah",
            "yep",
            "yes please",
            "yes please do",
            "confirm",
            "yes confirm",
            "go ahead",
            "yes go ahead",
            "correct",
            "that's correct",
            "book it",
            "yes book it",
            "sounds good",
            "okay",
            "sure",
            "1",
        }
        if (draft.get("ready") or draft.get("committing")) and reply in confirmations:
            self.trace["affirmative"] = True
            self._require(draft["intent"])
            self._check_details(draft["details"])
            if not draft.get("committing") and (
                not history
                or not draft.get("review_id")
                or history[-1].get("review") != draft["review_id"]
            ):
                raise Blocked(
                    "review_required",
                    "Please repeat your details so I can review them before confirming.",
                )
        if draft.get("committing"):
            if reply in confirmations:
                self.trace["retry"] = True
                return await self._commit(draft)
            return "Your last confirmation is still being checked. Say yes to retrieve or retry that reservation."
        if draft.get("receipt"):
            if reply in confirmations:
                return draft["receipt"]
            draft = {}
        if draft.get("ready") and reply in confirmations:
            if draft["intent"] == "book":
                draft["committing"] = True
                if not await self.redis.replace_pending_action(
                    self.current_call_sid, expected, draft
                ):
                    return (
                        "The booking details changed. Please review the latest request."
                    )
                return await self._commit(draft)
            claimed = await self.redis.claim_pending_action(
                self.current_call_sid, draft
            )
            if not claimed:
                return (
                    "That request has changed. Could you repeat what you'd like to do?"
                )
            return await self._commit(draft)

        if draft and reply in {
            "cancel",
            "cancel it",
            "never mind",
            "nevermind",
            "stop",
        }:
            if not await self.redis.claim_pending_action(
                self.current_call_sid, expected
            ):
                return "The request changed. Please repeat what you would like to do."
            self.trace["discarded"] = draft.get("intent")
            return "I've dropped that request. What else can I help with?"
        if draft.get("ready") and reply in {"no", "nope", "no thanks"}:
            draft["ready"] = False
            if not await self.redis.replace_pending_action(
                self.current_call_sid, expected, draft
            ):
                return "The request changed. Please repeat your correction."
            return "What would you like to change? You can also say cancel."

        facts = await business_facts(settings) if self.policy.questions else []
        facts = [f for f in facts if not self.policy.violation(f["answer"])]
        history = [
            {"role": m["role"], "content": m["content"]}
            for m in history[-10:]
            if not self.policy.violation(m["content"])
        ]
        if draft:
            self._check_details(draft["details"])
        try:
            turn = await self.llm.interpret(speech, history, draft, settings, facts)
        except Exception as exc:
            logger.warning(
                "Interpreting the caller turn failed: %s", type(exc).__name__
            )
            raise Blocked(
                "interpretation_failed",
                "I couldn't understand that turn. Could you say it again?",
            ) from exc
        self.trace["intent"] = turn.intent
        if turn.intent == "discard_draft" and draft:
            if not await self.redis.claim_pending_action(
                self.current_call_sid, expected
            ):
                return "The request changed. Please repeat what you would like to do."
            self.trace["discarded"] = draft.get("intent")
            return "I've dropped that request. What else can I help with?"

        if turn.intent in {"unsafe", "other", "discard_draft"}:
            raise Blocked(turn.intent)
        self._require(turn.intent)
        if turn.fact_ids:
            self._require("question")
        self._check_details(turn.details.model_dump(exclude_none=True))
        if turn.intent == "staff":
            return await self._callback(settings, "staff")
        if turn.intent == "status":
            if not turn.appointment_id:
                phone = clean_phone(self.caller_number)
                if not phone:
                    return "Please contact the front desk to look up your appointment."
                async with database_session() as db:
                    rows = await db.appointment.find_many(
                        where={
                            **caller_appointments(phone),
                            "status": {"in": ["scheduled", "confirmed"]},
                        },
                        order={"created_at": "desc"},
                        take=3,
                    )
                self.trace["resolved"] = bool(rows)
                if not rows:
                    return "I found no active bookings for this calling number. Do you have a reference?"
                return (
                    "Your latest bookings are "
                    + "; ".join(
                        f"{r.appointment_type} on {r.preferred_date} at {r.preferred_time}, reference {r.id}"
                        for r in rows
                    )
                    + "."
                )
            result = await check_appointment_status(
                turn.appointment_id, self.caller_number
            )
            self.trace["resolved"] = result["success"]
            if result["success"]:
                return f"Your {result['appointment_type']} appointment is {result['status']} for {result['date']} at {result['time']}."
            return result["message"]
        if turn.intent == "lookup_contact":
            phone = clean_phone(self.caller_number)
            if not phone:
                return "I couldn't verify the calling number for that lookup."
            result = await get_customer_info(
                turn.details.phone or phone, caller_number=phone
            )
            self.trace["resolved"] = result["success"]
            if result["success"]:
                return f"The contact name on file is {result['customer']['name']}."
            return result["message"]

        answer = ""
        if turn.intent == "question" or turn.fact_ids:
            answers = [
                facts[i]["answer"]
                for i in dict.fromkeys(turn.fact_ids)
                if 0 <= i < len(facts)
            ]
            if not answers:
                if self.policy.callbacks and self.policy.callback_on_unknown:
                    return await self._callback(settings, "unknown_question")
                raise Blocked(
                    "unknown_question", "I don't have that information on file."
                )
            answer = " ".join(answers)
            self.trace["facts"] = answers
            self.trace["resolved"] = True
        if turn.intent in {"book", "availability", "save_contact"}:
            intent = "book" if turn.intent == "availability" else turn.intent
            if draft.get("intent") != intent:
                draft = {"intent": intent, "details": {}}
        if not draft.get("intent") or not self.policy.allows(draft["intent"]):
            return answer
        details = draft["details"]
        if turn.intent != "question":
            details.update(turn.details.model_dump(exclude_none=True))
        phone = details.get("phone", self.caller_number)
        details["phone"] = clean_phone(phone)
        if draft["intent"] == "book":
            ready, prompt = await self._review_booking(
                draft, settings, turn.intent == "availability"
            )
            if ready:
                draft["booking_key"] = uuid4().hex
        elif not details["phone"] or details["phone"] != clean_phone(
            self.caller_number
        ):
            ready, prompt = (
                False,
                "I can only save contact details for the number you called from.",
            )
        elif not details.get("customer_name") or not details["phone"]:
            ready, prompt = False, "What name and phone number should I save?"
        else:
            email = f" and email {details['email']}" if details.get("email") else ""
            ready, prompt = (
                True,
                f"Save {details['customer_name']} with phone {details['phone']}{email}?",
            )
        if self.policy.violation(prompt):
            raise Blocked("unsafe_response")
        if ready:
            draft["review_id"] = uuid4().hex
        draft["ready"] = ready
        if not await self.redis.replace_pending_action(
            self.current_call_sid, expected, draft
        ):
            return "I couldn't keep those details. Please try again."
        if ready:
            self.trace["review"] = draft["review_id"]
        self.review = ready
        return " ".join(part for part in (answer, prompt) if part)

    async def _callback(self, settings, reason):
        phone = clean_phone(self.caller_number)
        if not phone:
            return f"Please contact the front desk at {settings['company_phone']} about an existing appointment."
        try:
            async with database_session() as db:
                await update_call_log(
                    db,
                    self.current_call_sid,
                    outcome="staff_callback",
                    callback_pending=True,
                    summary="Caller requested staff assistance."
                    if reason == "staff"
                    else "Unanswered business question.",
                )
        except Exception:
            logger.exception("Saving the callback request failed")
            return f"I couldn't record your callback request. Please contact {settings['company_phone']}."
        self.trace["callback"] = True
        await audit(self.current_call_sid, "escalate", reason)
        return "I've recorded your callback request for the front desk. Your existing appointment is unchanged."

    async def _review_booking(self, draft, settings, asking_times):
        details = draft["details"]
        service = service_for(details.get("appointment_type"), settings["services"])
        if not service:
            return False, "Which service would you like? We offer " + ", ".join(
                settings["services"]
            ) + "."
        details["appointment_type"], duration = service
        day = details.get("preferred_date")
        requested = details.get("preferred_time")
        if asking_times and not day:
            return False, "Which day would you like me to check?"
        if day:
            try:
                date.fromisoformat(day)
                if requested:
                    time.fromisoformat(requested)
            except ValueError:
                return False, "Could you repeat the date and time?"
            try:
                ok, options = await available_times(day, duration, settings, requested)
            except Exception:
                logger.exception("Looking up availability failed")
                return (
                    False,
                    "I couldn't check availability just now. Could you ask me to check again?",
                )
            if asking_times:
                self.trace["resolved"] = True
            if not options and not ok:
                details.pop("preferred_time", None)
                return (
                    False,
                    f"I have no available times on {day}. Which other day works for you?",
                )
            if not ok or asking_times:
                details.pop("preferred_time", None)
                return (
                    False,
                    f"On {day} I can offer {', '.join(options) or requested}. Which time works?",
                )
        draft["reviewed_duration"] = duration
        draft["reviewed_timezone"] = settings["company_timezone"]
        return booking_prompt(
            details,
            settings["company_timezone"],
            settings["company_hours"],
            weekly_hours=settings["weekly_hours"],
            duration=duration,
        )

    async def _commit(self, draft):
        expected = deepcopy(draft)
        self.trace.update(intent=draft["intent"], confirmation=draft.get("review_id"))
        details = draft["details"].copy()
        if draft["intent"] == "save_contact":
            result = await save_customer_data(
                details["customer_name"],
                details["phone"],
                details.get("email"),
                caller_number=self.caller_number,
            )
            self.trace["contact_saved"] = result["success"]
            return result["message"]
        # Keep the reviewed draft until the database has a durable receipt. A
        # repeat confirmation uses the same unique key, including after a crash.
        if not draft.get("booking_key"):
            draft["ready"] = False
            draft.pop("committing", None)
            await self.redis.replace_pending_action(
                self.current_call_sid, expected, draft
            )
            return "Please repeat the appointment details so I can check the slot."
        details["customer_phone"] = details.pop("phone")
        details.pop("email", None)
        result = await book_appointment(
            **details,
            call_sid=self.current_call_sid,
            calling_number=self.caller_number,
            booking_key=draft["booking_key"],
            reviewed_duration=draft.get("reviewed_duration"),
            reviewed_timezone=draft.get("reviewed_timezone"),
        )
        if result.get("success"):
            self.trace["appointment"] = result["appointment_id"]
            self.trace["slot"] = [
                details["preferred_date"],
                details["preferred_time"],
                draft.get("reviewed_duration"),
            ]
            message = f"{result['message']} Your appointment reference is {result['appointment_id']}. Is there anything else I can help with?"
            await self.redis.replace_pending_action(
                self.current_call_sid, expected, {"receipt": message}
            )
            return message
        if result.get("unavailable") or result.get("review"):
            draft["details"].pop("preferred_time", None)
            draft["ready"] = False
            draft.pop("committing", None)
            await self.redis.replace_pending_action(
                self.current_call_sid, expected, draft
            )
        return result["message"]

    # --- persistence ----------------------------------------------------------
    async def _append(self, role: str, content: str, *, failure=False):
        message = {"role": role, "content": content}
        if failure:
            message["failure"] = "1"
        elif role == "assistant" and self.review:
            message["review"] = self.trace["review"]
        if role == "assistant" and self.trace:
            message["evaluation"] = json.dumps(self.trace)
        self.conversation_history.append(message)
        await self.redis.add_conversation_message(self.current_call_sid, message)

    async def _update_call_log(self):
        try:
            transcript = "\n".join(
                f"{m['role']}: {m['content']}" for m in self.conversation_history
            )
            async with database_session() as db:
                trace = [
                    json.loads(m["evaluation"])
                    for m in self.conversation_history
                    if "evaluation" in m
                ]
                await update_call_log(
                    db,
                    self.current_call_sid,
                    transcript=transcript,
                    evaluation_trace=json.dumps(trace),
                )
        except Exception:
            logger.exception("Log Update Error")
