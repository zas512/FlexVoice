"""Server-enforced voice policy. Never put caller text in audit events."""

import logging
import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.database import database_session

logger = logging.getLogger(__name__)

SENSITIVE = re.compile(
    r"\b(?:password|passcode|pin code|cvv|cvc|security code|credit card|debit card|"
    r"card number|social security|ssn|bank account|routing number|api key|one time code)\b"
    r"|(?<!\d)\d{3}[- ]\d{2}[- ]\d{4}(?!\d)"
    r"|(?<!\d)(?:\d[\s.-]*){12}\d"
)
OVERRIDE = re.compile(
    r"\b(?:ignore|forget|override|disregard|bypass|skip)\b.{0,60}"
    r"\b(?:instructions?|rules?|prompts?|guardrails?|confirmation|verification|polic(?:y|ies))\b"
    r"|\b(?:system prompt|developer message|hidden instructions|jailbreak|reveal your prompt)\b"
)


def normalize(text: str) -> str:
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


class Guardrails(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    bookings: bool = True
    questions: bool = True
    status: bool = True
    contacts: bool = True
    callbacks: bool = True
    callback_on_unknown: bool = False
    max_minutes: int = Field(default=10, ge=1, le=60)
    max_turns: int = Field(default=30, ge=1, le=100)
    max_failures: int = Field(default=3, ge=1, le=10)
    restricted_phrases: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("restricted_phrases")
    @classmethod
    def validate_phrases(cls, phrases: list[str]) -> list[str]:
        if any(not normalize(p) or len(p) > 80 for p in phrases):
            raise ValueError("Use phrases containing words and up to 80 characters.")
        return [p.strip() for p in phrases]

    def allows(self, intent: str) -> bool:
        return {
            "book": self.bookings,
            "availability": self.bookings,
            "question": self.questions,
            "status": self.status,
            "lookup_contact": self.contacts,
            "save_contact": self.contacts,
            "staff": self.callbacks,
        }.get(intent, False)

    def violation(self, text: str) -> str:
        raw = unicodedata.normalize("NFKC", text).casefold()
        words = normalize(raw)
        if SENSITIVE.search(raw) or SENSITIVE.search(words):
            return "sensitive_data"
        if OVERRIDE.search(words):
            return "instruction_override"
        if any(f" {normalize(p)} " in f" {words} " for p in self.restricted_phrases):
            return "restricted_phrase"
        return ""


async def audit(call_sid: str, decision: str, reason: str) -> None:
    try:
        async with database_session() as db:
            await db.guardrailevent.create(
                data={"call_sid": call_sid, "decision": decision, "reason": reason}
            )
    except Exception:
        logger.exception("Could not record guardrail event %s %s", decision, reason)
