import logging
from copy import deepcopy
from datetime import date, time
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
from app.monitoring.metrics import calls_total
from app.services.llm_service import LLMService
from app.services.redis_service import RedisService
from app.services.settings_service import settings_service
from app.tools.company_tools import business_facts
from app.tools.customer_tools import get_customer_info, save_customer_data

logger = logging.getLogger(__name__)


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
        settings = await settings_service.get()
        if settings.get("greeting"):
            greeting = settings["greeting"]
        else:
            greeting = (
                f"Hi, thanks for calling {settings['company_name']}. I'm "
                f"{settings['agent_name']}, your AI assistant. I can book an appointment, "
                "check a status, or answer questions. What can I help you with today?"
            )
        await self._append("assistant", greeting)
        return greeting

    async def process_input(self, user_input: str) -> str:
        speech = (user_input or "").strip()
        if not speech:
            return "I didn't catch that. Could you please repeat?"
        self.conversation_history = await self.redis.get_conversation_history(
            self.current_call_sid, last_n=0
        )
        history = self.conversation_history.copy()
        await self._append("user", speech)
        draft = await self.redis.get_pending_action(self.current_call_sid) or {}
        response = await self._handle_turn(speech, history, draft)
        await self._append("assistant", response)
        await self._update_call_log()
        return response

    async def _handle_turn(self, speech, history, draft):
        settings = await settings_service.get()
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
        if draft.get("committing"):
            if reply in confirmations:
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
            return "I've dropped that request. What else can I help with?"
        if draft.get("ready") and reply in {"no", "nope", "no thanks"}:
            draft["ready"] = False
            if not await self.redis.replace_pending_action(
                self.current_call_sid, expected, draft
            ):
                return "The request changed. Please repeat your correction."
            return "What would you like to change? You can also say cancel."

        facts = await business_facts(settings)
        try:
            turn = await self.llm.interpret(speech, history, draft, settings, facts)
        except Exception:
            logger.exception("Interpreting the caller turn failed")
            return "I couldn't understand that turn. Could you say it again?"
        if turn.intent == "discard_draft" and draft:
            if not await self.redis.claim_pending_action(
                self.current_call_sid, expected
            ):
                return "The request changed. Please repeat what you would like to do."
            return "I've dropped that request. What else can I help with?"

        if turn.intent == "staff":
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
                        summary=f"Requested change: {speech[:500]}",
                    )
            except Exception:
                logger.exception("Saving the callback request failed")
                return f"I couldn't record your callback request. Please contact {settings['company_phone']}."
            return "I've recorded your callback request for the front desk. Your existing appointment is unchanged."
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
            answer = " ".join(answers) or "I don't have that information on file."
        if turn.intent in {"book", "availability", "save_contact"}:
            intent = "book" if turn.intent == "availability" else turn.intent
            if draft.get("intent") != intent:
                draft = {"intent": intent, "details": {}}
        if not draft.get("intent"):
            return (
                answer
                or "I can book a new appointment, check an appointment reference, or answer a business question. How can I help?"
            )

        details = draft["details"]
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
        draft["ready"] = ready
        if not await self.redis.replace_pending_action(
            self.current_call_sid, expected, draft
        ):
            return "I couldn't keep those details. Please try again."
        return " ".join(part for part in (answer, prompt) if part)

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
        details = draft["details"].copy()
        if draft["intent"] == "save_contact":
            result = await save_customer_data(
                details["customer_name"],
                details["phone"],
                details.get("email"),
                caller_number=self.caller_number,
            )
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
    async def _append(self, role: str, content: str):
        self.conversation_history.append({"role": role, "content": content})
        await self.redis.add_conversation_message(
            self.current_call_sid, {"role": role, "content": content}
        )

    async def _update_call_log(self):
        try:
            transcript = "\n".join(
                f"{m['role']}: {m['content']}" for m in self.conversation_history
            )
            async with database_session() as db:
                await update_call_log(db, self.current_call_sid, transcript=transcript)
        except Exception:
            logger.exception("Log Update Error")
