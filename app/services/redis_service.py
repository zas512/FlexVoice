import json
import time
from typing import Any, Dict, List, Optional

import redis.asyncio as redis

from app.config import config


def _safe(default):
    """Return a decorator that fails soft (logging) if Redis is unreachable.

    The voice path must keep working when Redis is down: sessions, history, and rate
    limiting degrade to permissive defaults rather than crashing the call.
    """

    def deco(fn):
        async def wrapper(*args, **kwargs):
            try:
                return await fn(*args, **kwargs)
            except Exception as e:
                print(f"Redis error in {fn.__name__}: {e}")
                return default() if callable(default) else default

        return wrapper

    return deco


class RedisService:
    def __init__(self):
        self.redis_url = config.REDIS_URL or "redis://localhost:6379/0"
        self.redis_client: Optional[redis.Redis] = None

    async def connect(self):
        """Initialize Redis connection."""
        if not self.redis_client:
            self.redis_client = redis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=False,
            )

    async def disconnect(self):
        """Close Redis connection."""
        if self.redis_client:
            await self.redis_client.close()
            self.redis_client = None

    # Session Management
    @_safe(lambda: False)
    async def create_session(self, call_sid: str, session_data: Dict[str, Any], ttl: int = 3600) -> bool:
        await self.connect()
        await self.redis_client.setex(f"session:{call_sid}", ttl, json.dumps(session_data))
        return True

    @_safe(lambda: None)
    async def get_session(self, call_sid: str) -> Optional[Dict[str, Any]]:
        await self.connect()
        data = await self.redis_client.get(f"session:{call_sid}")
        return json.loads(data) if data else None

    @_safe(lambda: False)
    async def update_session(self, call_sid: str, updates: Dict[str, Any]) -> bool:
        session = await self.get_session(call_sid)
        if session:
            session.update(updates)
            await self.create_session(call_sid, session)
            return True
        return False

    @_safe(lambda: False)
    async def delete_session(self, call_sid: str) -> bool:
        await self.connect()
        await self.redis_client.delete(f"session:{call_sid}")
        return True

    # Conversation History
    @_safe(lambda: False)
    async def add_conversation_message(self, call_sid: str, message: Dict[str, str]) -> bool:
        await self.connect()
        await self.redis_client.rpush(f"conversation:{call_sid}", json.dumps(message))
        await self.redis_client.expire(f"conversation:{call_sid}", 3600)
        return True

    @_safe(lambda: [])
    async def get_conversation_history(self, call_sid: str, last_n: int = 10) -> List[Dict[str, str]]:
        await self.connect()
        messages = await self.redis_client.lrange(f"conversation:{call_sid}", -last_n, -1)
        return [json.loads(m) for m in messages]

    @_safe(lambda: False)
    async def clear_conversation(self, call_sid: str) -> bool:
        await self.connect()
        await self.redis_client.delete(f"conversation:{call_sid}")
        return True

    # Rate Limiting
    @_safe(lambda: True)
    async def check_rate_limit(self, client_id: str, max_calls: int = 20, window: int = 3600) -> bool:
        """Fail-open: if Redis is down we allow the call rather than dropping it."""
        if not client_id:
            return True
        await self.connect()
        key = f"ratelimit:{client_id}"
        current = await self.redis_client.get(key)

        if current and int(current) >= max_calls:
            return False

        pipe = self.redis_client.pipeline()
        pipe.incr(key)
        pipe.expire(key, window)
        await pipe.execute()
        return True

    # Audio cache (served to Twilio via GET /audio/{token})
    @_safe(lambda: False)
    async def store_audio(self, token: str, audio_bytes: bytes, ttl: int = 120) -> bool:
        await self.connect()
        await self.redis_client.setex(f"audio:{token}", ttl, audio_bytes)
        return True

    @_safe(lambda: None)
    async def get_audio(self, token: str) -> Optional[bytes]:
        await self.connect()
        data = await self.redis_client.get(f"audio:{token}")
        return data if isinstance(data, bytes) else None

    # Pending tool actions (confirmation flow)
    @_safe(lambda: False)
    async def set_pending_action(self, call_sid: str, action: Dict[str, Any], ttl: int = 300) -> bool:
        await self.connect()
        await self.redis_client.setex(f"pending_action:{call_sid}", ttl, json.dumps(action))
        return True

    @_safe(lambda: None)
    async def get_pending_action(self, call_sid: str) -> Optional[Dict[str, Any]]:
        await self.connect()
        data = await self.redis_client.get(f"pending_action:{call_sid}")
        return json.loads(data) if data else None

    @_safe(lambda: False)
    async def replace_pending_action(self, call_sid: str, expected: dict, action: dict) -> bool:
        await self.connect()
        script = """
        local current = redis.call('GET', KEYS[1])
        if (not current and ARGV[1] == '{}') or current == ARGV[1] then
            redis.call('SET', KEYS[1], ARGV[2], 'EX', 3600)
            return 1
        end
        return 0
        """
        return bool(await self.redis_client.eval(script, 1, f"pending_action:{call_sid}",
                                                  json.dumps(expected), json.dumps(action)))

    @_safe(lambda: False)
    async def claim_pending_action(self, call_sid: str, expected: dict) -> bool:
        """Only one callback can execute the exact draft the caller reviewed."""
        await self.connect()
        script = """
        if redis.call('GET', KEYS[1]) == ARGV[1] then
            return redis.call('DEL', KEYS[1])
        end
        return 0
        """
        return bool(await self.redis_client.eval(
            script, 1, f"pending_action:{call_sid}", json.dumps(expected)
        ))

    @_safe(lambda: False)
    async def clear_pending_action(self, call_sid: str) -> bool:
        await self.connect()
        await self.redis_client.delete(f"pending_action:{call_sid}")
        return True

    # Active Calls Tracking
    @_safe(lambda: False)
    async def track_active_call(self, call_sid: str) -> bool:
        await self.connect()
        await self.redis_client.zadd("active_calls:expiry", {call_sid: time.time() + 3600})
        return True

    @_safe(lambda: False)
    async def untrack_active_call(self, call_sid: str) -> bool:
        await self.connect()
        await self.redis_client.zrem("active_calls:expiry", call_sid)
        return True

    @_safe(lambda: 0)
    async def get_active_call_count(self) -> int:
        await self.connect()
        await self.redis_client.zremrangebyscore("active_calls:expiry", "-inf", time.time())
        return await self.redis_client.zcard("active_calls:expiry")
