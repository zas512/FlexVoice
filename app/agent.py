import json
import re
from typing import Any, Dict, List, Optional

from app.config import config
from app.db.crud import create_call_log, update_call_log
from app.db.database import AsyncSessionLocal
from app.monitoring.metrics import calls_total
from app.services.llm_service import LLMService
from app.services.redis_service import RedisService
from app.services.settings_service import settings_service
from app.tools.appointment_tools import book_appointment, check_appointment_status
from app.tools.company_tools import get_company_info
from app.tools.customer_tools import get_customer_info, save_customer_data

TOOL_RE = re.compile(r"\[TOOL_CALL:\s*([^\]\[]+?)\]", re.IGNORECASE)
_WRITE_TOOLS = {"book_appointment", "save_customer_data"}
_READ_TOOLS = {"get_customer_data", "check_appointment_status", "get_company_info"}

_CONFIRM = ("yes", "yeah", "yep", "yup", "sure", "okay", "ok ", "ok,", "go ahead",
            "please do", "confirm", "correct", "sounds good", "do it", "book it",
            "book the appointment", "please")
_CANCEL = ("no", "nope", "cancel", "don't", "do not", "never mind", "stop", "abort")


def _is_confirmation(text: str) -> bool:
    t = (text or "").lower().strip()
    if not t:
        return False
    if any(t.startswith(c) or c in t for c in _CANCEL):
        return False
    return any(t.startswith(c) or c in t for c in _CONFIRM)


def _parse_tool_call(response: str) -> Optional[tuple[str, Dict[str, str]]]:
    """Extract the first [TOOL_CALL: name(params)] from the LLM response."""
    m = TOOL_RE.search(response or "")
    if not m:
        return None
    raw = m.group(1).strip()
    if "(" not in raw:
        return None
    name, _, rest = raw.partition("(")
    name = name.strip()
    params_str = rest.rsplit(")", 1)[0].strip()

    params: Dict[str, str] = {}
    if params_str:
        for pair in params_str.split(","):
            if "=" in pair:
                key, _, value = pair.partition("=")
                params[key.strip()] = value.strip().strip('"\'')
    return name, params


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
        user_input = (user_input or "").strip()
        if not user_input:
            return "I didn't catch that. Could you please repeat?"

        await self._append("user", user_input)

        # Pending write-action awaiting confirmation?
        pending = await self.redis.get_pending_action(self.current_call_sid)
        if pending:
            if _is_confirmation(user_input):
                await self.redis.clear_pending_action(self.current_call_sid)
                return await self._run_pending(pending)
            else:
                await self.redis.clear_pending_action(self.current_call_sid)

        response = await self.llm.generate_response(user_input, self.conversation_history)

        tool_call = _parse_tool_call(response)
        if tool_call:
            name, params = tool_call
            if name in _WRITE_TOOLS:
                # Defer: ask for confirmation before any side effect.
                await self.redis.set_pending_action(
                    self.current_call_sid,
                    {"tool": name, "params": params},
                )
            elif name in _READ_TOOLS:
                result = await self._execute_tool(name, params)
                formatted = await self.llm.generate_response(
                    f"Tool result: {json.dumps(result)}", self.conversation_history
                )
                response = formatted
            else:
                response = "I can't do that yet. Could you ask for something else?"

        await self._append("assistant", response)
        await self._update_call_log()
        return response

    async def _run_pending(self, pending: Dict[str, Any]) -> str:
        """Execute a confirmed write action and return a natural confirmation."""
        result = await self._execute_tool(pending["tool"], pending.get("params") or {})
        response = await self.llm.generate_response(
            f"Tool result: {json.dumps(result)}", self.conversation_history
        )
        await self._append("assistant", response)
        await self._update_call_log()
        return response

    # --- tools ---------------------------------------------------------------
    async def _execute_tool(self, func_name: str, params: Dict[str, str]) -> Dict[str, Any]:
        try:
            if func_name == "save_customer_data":
                return await save_customer_data(
                    name=params.get("name", ""),
                    phone=params.get("phone", ""),
                    email=params.get("email"),
                )
            if func_name == "get_customer_data":
                return await get_customer_info(
                    params.get("phone", ""), caller_number=self.caller_number
                )
            if func_name == "book_appointment":
                return await book_appointment(
                    customer_phone=params.get("phone", ""),
                    customer_name=params.get("customer_name", ""),
                    appointment_type=params.get("appointment_type", "service"),
                    vehicle_make=params.get("vehicle_make", ""),
                    vehicle_model=params.get("vehicle_model", ""),
                    vehicle_year=params.get("vehicle_year", ""),
                    preferred_date=params.get("preferred_date", ""),
                    preferred_time=params.get("preferred_time", ""),
                    call_sid=self.current_call_sid,
                )
            if func_name == "check_appointment_status":
                try:
                    appointment_id = int(params.get("appointment_id", 0))
                except ValueError:
                    return {"success": False, "message": "Invalid appointment id."}
                return await check_appointment_status(appointment_id)
            if func_name == "get_company_info":
                return await get_company_info(params.get("query", ""))
            return {"success": False, "message": "Unknown tool requested."}
        except Exception as e:
            print(f"Tool Execution Error: {e}")
            return {"success": False, "message": "Error executing that request."}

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
