import json
import logging
import time
from typing import Any

import redis.asyncio as redis

from app.config import config

logger = logging.getLogger(__name__)


def _safe(default):
    """Return a decorator that fails soft (logging) if Redis is unreachable.

    The voice path must keep working when Redis is down: sessions, history, and rate
    limiting degrade to permissive defaults rather than crashing the call.
    """

    def deco(fn):
        async def wrapper(*args, **kwargs):
            try:
                return await fn(*args, **kwargs)
            except Exception:
                logger.exception(
                    "Redis operation failed", extra={"operation": fn.__name__}
                )
                return default() if callable(default) else default

        return wrapper

    return deco


class RedisService:
    def __init__(self):
        self.redis_url = config.REDIS_URL or "redis://localhost:6379/0"
        self.redis_client: redis.Redis | None = None

    async def connect(self) -> redis.Redis:
        """Initialize Redis connection."""
        if not self.redis_client:
            self.redis_client = redis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=False,
            )

        return self.redis_client

    async def disconnect(self):
        """Close Redis connection."""
        if self.redis_client:
            await self.redis_client.aclose()
            self.redis_client = None

    # Session Management
    @_safe(lambda: False)
    async def create_session(
        self, call_sid: str, session_data: dict[str, Any], ttl: int = 3600
    ) -> bool:
        client = await self.connect()
        await client.setex(f"session:{call_sid}", ttl, json.dumps(session_data))
        return True

    @_safe(lambda: None)
    async def get_session(self, call_sid: str) -> dict[str, Any] | None:
        client = await self.connect()
        data = await client.get(f"session:{call_sid}")
        return json.loads(data) if data else None

    @_safe(lambda: False)
    async def delete_session(self, call_sid: str) -> bool:
        client = await self.connect()
        await client.delete(f"session:{call_sid}")
        return True

    # Conversation History
    @_safe(lambda: False)
    async def add_conversation_message(
        self, call_sid: str, message: dict[str, str]
    ) -> bool:
        client = await self.connect()
        await client.rpush(f"conversation:{call_sid}", json.dumps(message))
        await client.expire(f"conversation:{call_sid}", 3600)
        return True

    @_safe(list)
    async def get_conversation_history(
        self, call_sid: str, last_n: int = 10
    ) -> list[dict[str, str]]:
        client = await self.connect()
        messages = await client.lrange(f"conversation:{call_sid}", -last_n, -1)
        return [json.loads(m) for m in messages]

    @_safe(lambda: False)
    async def clear_conversation(self, call_sid: str) -> bool:
        client = await self.connect()
        await client.delete(f"conversation:{call_sid}")
        return True

    # Rate Limiting
    @_safe(lambda: True)
    async def check_rate_limit(
        self, client_id: str, max_calls: int = 20, window: int = 3600
    ) -> bool:
        """Fail-open: if Redis is down we allow the call rather than dropping it."""
        if not client_id:
            return True
        client = await self.connect()
        key = f"ratelimit:{client_id}"
        current = await client.get(key)

        if current and int(current) >= max_calls:
            return False

        pipe = client.pipeline()
        pipe.incr(key)
        pipe.expire(key, window)
        await pipe.execute()
        return True

    # Audio cache (served to Twilio via GET /audio/{token})
    @_safe(lambda: False)
    async def store_audio(self, token: str, audio_bytes: bytes, ttl: int = 120) -> bool:
        client = await self.connect()
        await client.setex(f"audio:{token}", ttl, audio_bytes)
        return True

    @_safe(lambda: None)
    async def get_audio(self, token: str) -> bytes | None:
        client = await self.connect()
        data = await client.get(f"audio:{token}")
        return data if isinstance(data, bytes) else None

    # Pending tool actions (confirmation flow)

    @_safe(lambda: None)
    async def get_pending_action(self, call_sid: str) -> dict[str, Any] | None:
        client = await self.connect()
        data = await client.get(f"pending_action:{call_sid}")
        return json.loads(data) if data else None

    @_safe(lambda: False)
    async def replace_pending_action(
        self, call_sid: str, expected: dict, action: dict
    ) -> bool:
        client = await self.connect()
        script = """
        local current = redis.call('GET', KEYS[1])
        if (not current and ARGV[1] == '{}') or current == ARGV[1] then
            redis.call('SET', KEYS[1], ARGV[2], 'EX', 3600)
            return 1
        end
        return 0
        """
        return bool(
            await client.eval(
                script,
                1,
                f"pending_action:{call_sid}",
                json.dumps(expected),
                json.dumps(action),
            )
        )

    @_safe(lambda: False)
    async def claim_pending_action(self, call_sid: str, expected: dict) -> bool:
        """Only one callback can execute the exact draft the caller reviewed."""
        client = await self.connect()
        script = """
        if redis.call('GET', KEYS[1]) == ARGV[1] then
            return redis.call('DEL', KEYS[1])
        end
        return 0
        """
        return bool(
            await client.eval(
                script, 1, f"pending_action:{call_sid}", json.dumps(expected)
            )
        )

    @_safe(lambda: False)
    async def clear_pending_action(self, call_sid: str) -> bool:
        client = await self.connect()
        await client.delete(f"pending_action:{call_sid}")
        return True

    # Active Calls Tracking
    @_safe(lambda: False)
    async def track_active_call(self, call_sid: str) -> bool:
        client = await self.connect()
        await client.zadd("active_calls:expiry", {call_sid: time.time() + 3600})
        return True

    @_safe(lambda: False)
    async def untrack_active_call(self, call_sid: str) -> bool:
        client = await self.connect()
        await client.zrem("active_calls:expiry", call_sid)
        return True

    @_safe(lambda: 0)
    async def get_active_call_count(self) -> int:
        client = await self.connect()
        await client.zremrangebyscore("active_calls:expiry", "-inf", time.time())
        return await client.zcard("active_calls:expiry")


redis_service = RedisService()
