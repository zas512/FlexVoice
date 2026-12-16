from typing import Dict, List, Optional

from app.booking_flow import booking_prompt, clean_phone, normalized_reply
from app.config import config
from app.db.crud import create_call_log, update_call_log
from app.db.database import AsyncSessionLocal
from app.monitoring.metrics import calls_total
from app.services.llm_service import LLMService
from app.services.redis_service import RedisService
from app.services.settings_service import settings_service
from app.tools.appointment_tools import book_appointment, check_appointment_status
from app.tools.company_tools import business_facts
from app.tools.customer_tools import get_customer_info, save_customer_data


class VoiceAgent:
    """Stateful voice agent. Conversation memory and pending write-actions are stored in
    Redis so they survive across individual Twilio webhook calls."""

    def __init__(
        self,
        company_name: Optional[str] = None,
        redis_service: Optional[RedisService] = None,
        call_sid: Optional[str] = None,
        caller_number: Optional[str] = None,
    ):
        self.llm = LLMService()
        self.company_name = company_name or config.COMPANY_NAME
        self.redis = redis_service or RedisService()
        self.conversation_history: List[Dict[str, str]] = []
        self.current_call_sid = call_sid
        self.caller_number = caller_number

    # --- lifecycle -------------------------------------------------------------
    async def initialize_call(self, call_sid: str, caller_number: str):
        self.current_call_sid = call_sid
        self.caller_number = caller_number
        self.conversation_history = await self.redis.get_conversation_history(call_sid)

        calls_total.labels(status="incoming").inc()
        async with AsyncSessionLocal() as db:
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
        self.conversation_history = await self.redis.get_conversation_history(self.current_call_sid, last_n=0)
        history = self.conversation_history.copy()
        await self._append("user", speech)
        draft = await self.redis.get_pending_action(self.current_call_sid) or {}
        response = await self._handle_turn(speech, history, draft)
        await self._append("assistant", response)
        await self._update_call_log()
        return response

    async def _handle_turn(self, speech, history, draft):
        settings = await settings_service.get()
        reply = normalized_reply(speech)
        if draft.get("ready") and reply in {
            "yes", "yeah", "yep", "yes please", "yes please do", "confirm", "yes confirm",
            "go ahead", "yes go ahead", "correct", "that's correct", "book it", "yes book it",
            "sounds good", "okay", "sure", "1",
        }:
            claimed = await self.redis.claim_pending_action(self.current_call_sid, draft)
            if not claimed:
                return "That request has changed. Could you repeat what you'd like to do?"
            return await self._commit(draft)

        if draft and reply in {"cancel", "cancel it", "never mind", "nevermind", "stop"}:
            await self.redis.clear_pending_action(self.current_call_sid)
            return "I've dropped that request. What else can I help with?"
        if draft.get("ready") and reply in {"no", "nope", "no thanks"}:
            draft["ready"] = False
            await self.redis.set_pending_action(self.current_call_sid, draft)
            return "What would you like to change? You can also say cancel."

        facts = await business_facts(settings)
        try:
            turn = await self.llm.interpret(speech, history, draft, settings, facts)
        except Exception:
            return "I couldn't understand that turn. Could you say it again?"
        if turn.intent == "discard_draft" and draft:
            await self.redis.clear_pending_action(self.current_call_sid)
            return "I've dropped that request. What else can I help with?"

        if turn.intent == "status":
            if not turn.appointment_id:
                return "What is your appointment reference number?"
            result = await check_appointment_status(turn.appointment_id, self.caller_number)
            if result["success"]:
                return f"Your {result['appointment_type']} appointment is {result['status']} for {result['date']} at {result['time']}."
            return result["message"]
        if turn.intent == "lookup_contact":
            phone = clean_phone(self.caller_number)
            if not phone:
                return "I couldn't verify the calling number for that lookup."
            result = await get_customer_info(turn.details.phone or phone, caller_number=phone)
            if result["success"]:
                return f"The contact name on file is {result['customer']['name']}."
            return result["message"]

        answer = ""
        if turn.intent == "question" or turn.fact_ids:
            answers = [facts[i]["answer"] for i in dict.fromkeys(turn.fact_ids) if 0 <= i < len(facts)]
            answer = " ".join(answers) or "I don't have that information on file."
        if turn.intent in {"book", "save_contact"}:
            if draft.get("intent") != turn.intent:
                draft = {"intent": turn.intent, "details": {}}
        if not draft.get("intent"):
            return answer or "I can book a new appointment, check an appointment reference, or answer a business question. How can I help?"

        details = draft["details"]
        details.update(turn.details.model_dump(exclude_none=True))
        phone = details.get("phone", self.caller_number)
        details["phone"] = clean_phone(phone)
        if draft["intent"] == "book":
            ready, prompt = booking_prompt(details, settings["company_timezone"], settings.get("company_hours"))
        elif not details.get("customer_name") or not details["phone"]:
            ready, prompt = False, "What name and phone number should I save?"
        else:
            email = f" and email {details['email']}" if details.get("email") else ""
            ready, prompt = True, f"Save {details['customer_name']} with phone {details['phone']}{email}?"
        draft["ready"] = ready
        if not await self.redis.set_pending_action(self.current_call_sid, draft):
            return "I couldn't keep those details. Please try again."
        return " ".join(part for part in (answer, prompt) if part)

    async def _commit(self, draft):
        details = draft["details"].copy()
        if draft["intent"] == "save_contact":
            result = await save_customer_data(details["customer_name"], details["phone"], details.get("email"))
            return result["message"]
        details["customer_phone"] = details.pop("phone")
        details.pop("email", None)
        result = await book_appointment(**details, call_sid=self.current_call_sid)
        if result.get("success"):
            return f"{result['message']} Your appointment reference is {result['appointment_id']}. Is there anything else I can help with?"
        if result.get("unavailable"):
            draft["details"].pop("preferred_time", None)
            draft["ready"] = False
            await self.redis.set_pending_action(self.current_call_sid, draft)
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
            async with AsyncSessionLocal() as db:
                await update_call_log(db, self.current_call_sid, transcript=transcript)
        except Exception as e:
            print(f"Log Update Error: {e}")
