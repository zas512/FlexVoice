import redis.asyncio as redis
from typing import Optional, Dict, Any, List
import json
from datetime import timedelta
from app.config import config

class RedisService:
    def __init__(self):
        self.redis_url = config.REDIS_URL or "redis://localhost:6379/0"
        self.redis_client = None
    
    async def connect(self):
        """Initialize Redis connection"""
        if not self.redis_client:
            self.redis_client = redis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=True
            )
    
    async def disconnect(self):
        """Close Redis connection"""
        if self.redis_client:
            await self.redis_client.close()
    
    # Session Management
    async def create_session(self, call_sid: str, session_data: Dict[str, Any], ttl: int = 3600) -> bool:
        """Create a new call session with TTL"""
        await self.connect()
        key = f"session:{call_sid}"
        session_json = json.dumps(session_data)
        await self.redis_client.setex(key, ttl, session_json)
        return True
    
    async def get_session(self, call_sid: str) -> Optional[Dict[str, Any]]:
        """Retrieve call session data"""
        await self.connect()
        key = f"session:{call_sid}"
        data = await self.redis_client.get(key)
        return json.loads(data) if data else None
    
    async def update_session(self, call_sid: str, updates: Dict[str, Any]) -> bool:
        """Update existing session data"""
        await self.connect()
        session = await self.get_session(call_sid)
        if session:
            session.update(updates)
            await self.create_session(call_sid, session)
            return True
        return False
    
    async def delete_session(self, call_sid: str) -> bool:
        """Delete a call session"""
        await self.connect()
        key = f"session:{call_sid}"
        await self.redis_client.delete(key)
        return True
    
    # Conversation History
    async def add_conversation_message(self, call_sid: str, message: Dict[str, str]) -> bool:
        """Add message to conversation history"""
        await self.connect()
        key = f"conversation:{call_sid}"
        message_json = json.dumps(message)
        await self.redis_client.rpush(key, message_json)
        await self.redis_client.expire(key, 3600)  # TTL 1 hour
        return True
    
    async def get_conversation_history(self, call_sid: str, last_n: int = 10) -> List[Dict[str, str]]:
        """Get recent conversation messages"""
        await self.connect()
        key = f"conversation:{call_sid}"
        messages = await self.redis_client.lrange(key, -last_n, -1)
        return [json.loads(msg) for msg in messages]
    
    async def clear_conversation(self, call_sid: str) -> bool:
        """Clear conversation history"""
        await self.connect()
        key = f"conversation:{call_sid}"
        await self.redis_client.delete(key)
        return True
    
    # Rate Limiting
    async def check_rate_limit(self, phone_number: str, max_calls: int = 10, window: int = 3600) -> bool:
        """Check if caller has exceeded rate limit"""
        await self.connect()
        key = f"ratelimit:{phone_number}"
        current = await self.redis_client.get(key)
        
        if current and int(current) >= max_calls:
            return False
        
        pipe = self.redis_client.pipeline()
        pipe.incr(key)
        pipe.expire(key, window)
        await pipe.execute()
        return True
    
    # Caching
    async def cache_dealership_info(self, key: str, data: Dict[str, Any], ttl: int = 3600) -> bool:
        """Cache dealership information"""
        await self.connect()
        cache_key = f"dealership:{key}"
        await self.redis_client.setex(cache_key, ttl, json.dumps(data))
        return True
    
    async def get_cached_dealership_info(self, key: str) -> Optional[Dict[str, Any]]:
        """Get cached dealership information"""
        await self.connect()
        cache_key = f"dealership:{key}"
        data = await self.redis_client.get(cache_key)
        return json.loads(data) if data else None
    
    # Active Calls Tracking
    async def track_active_call(self, call_sid: str) -> bool:
        """Add call to active calls set"""
        await self.connect()
        await self.redis_client.sadd("active_calls", call_sid)
        return True
    
    async def untrack_active_call(self, call_sid: str) -> bool:
        """Remove call from active calls set"""
        await self.connect()
        await self.redis_client.srem("active_calls", call_sid)
        return True
    
    async def get_active_call_count(self) -> int:
        """Get number of active calls"""
        await self.connect()
        return await self.redis_client.scard("active_calls")