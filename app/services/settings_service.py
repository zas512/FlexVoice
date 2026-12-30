import json
import logging
import time
from typing import Any, cast

from prisma.types import AgentSettingsCreateInput, AgentSettingsUpdateInput

from app.booking.schedule import DEFAULT_SERVICES, legacy_week, spoken_hours
from app.config import config
from app.db.database import database_session
from app.guardrails import Guardrails

logger = logging.getLogger(__name__)

# Field name -> (env fallback)
_FIELDS = {
    "agent_name": "AGENT_NAME",
    "greeting": None,
    "company_name": "COMPANY_NAME",
    "weekly_hours": None,
    "services": None,
    "guardrails": None,
    "company_hours": "COMPANY_HOURS",
    "company_address": "COMPANY_ADDRESS",
    "company_phone": "COMPANY_PHONE",
    "company_timezone": "COMPANY_TIMEZONE",
    "elevenlabs_voice_id": "ELEVENLABS_VOICE_ID",
    "elevenlabs_voice_name": "ELEVENLABS_VOICE_NAME",
    "elevenlabs_model": "ELEVENLABS_MODEL",
    "elevenlabs_stability": None,
    "elevenlabs_similarity": None,
    "llm_model": "LLM_MODEL",
    "agent_instructions": "AGENT_INSTRUCTIONS",
}

# Fields that are exposed/writable through the admin API.
WRITABLE_FIELDS = set(_FIELDS.keys())


class SettingsService:
    """Reads the single-row AgentSettings table, merging DB values over env defaults.

    Results are cached briefly so the hot voice path doesn't hit the DB on every turn;
    updates invalidate the cache immediately.
    """

    def __init__(self, cache_ttl_seconds: float = 5.0):
        self._cache: dict[str, Any] | None = None
        self._cache_at: float = 0.0
        self._cache_ttl = cache_ttl_seconds

    async def get(self, *, force: bool = False) -> dict[str, Any]:
        """Return current settings as a flat dict (DB value or env fallback)."""
        now = time.time()
        if (
            not force
            and self._cache is not None
            and (now - self._cache_at) < self._cache_ttl
        ):
            return self._cache

        merged: dict[str, Any] = {
            field: getattr(config, _FIELDS[field]) if _FIELDS[field] else None
            for field in _FIELDS
        }
        try:
            async with database_session() as db:
                row = await db.agentsettings.find_unique(where={"id": 1})
            if row:
                for field in _FIELDS:
                    value = getattr(row, field, None)
                    if value is not None:
                        merged[field] = value
        except Exception:
            logger.exception("Reading saved business settings failed")
            # Without the saved schedule we cannot promise that a slot is open.
            merged["weekly_hours"] = "{}"
            merged["guardrails_unavailable"] = True

        merged["guardrails"] = Guardrails.model_validate_json(
            merged["guardrails"] if merged["guardrails"] is not None else "{}"
        ).model_dump()

        if merged["weekly_hours"] is None:
            merged["weekly_hours"] = legacy_week(merged["company_hours"] or "")
        else:
            merged["weekly_hours"] = json.loads(merged["weekly_hours"])
            merged["company_hours"] = spoken_hours(merged["weekly_hours"])
        merged["services"] = (
            json.loads(merged["services"])
            if merged["services"]
            else DEFAULT_SERVICES.copy()
        )
        self._cache = merged
        self._cache_at = now
        return merged

    async def update(self, data: dict[str, Any]) -> dict[str, Any]:
        """Persist settings (only known fields, skipping nulls) and invalidate the cache."""
        clean = {
            k: v for k, v in data.items() if k in WRITABLE_FIELDS and v is not None
        }
        if "company_hours" in clean and "weekly_hours" not in clean:
            clean["weekly_hours"] = legacy_week(clean["company_hours"])
            if not clean["weekly_hours"]:
                raise ValueError("Please configure opening intervals for each weekday.")
        if "weekly_hours" in clean:
            clean["company_hours"] = spoken_hours(clean["weekly_hours"])
        for field in ("weekly_hours", "services", "guardrails"):
            if field in clean:
                clean[field] = json.dumps(clean[field])
        async with database_session() as db:
            row = await db.agentsettings.find_unique(where={"id": 1})
            if row:
                await db.agentsettings.update(
                    where={"id": 1}, data=cast(AgentSettingsUpdateInput, clean)
                )
            else:
                await db.agentsettings.create(
                    data=cast(AgentSettingsCreateInput, {"id": 1, **clean})
                )
        self._cache = None
        return await self.get(force=True)


settings_service = SettingsService()
