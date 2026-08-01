import asyncio
import functools
from typing import Type, Tuple, Callable, Any
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_log,
    after_log
)
import logging
from circuitbreaker import circuit

logger = logging.getLogger(__name__)

class RetryConfig:
    """Configuration for retry behavior"""
    MAX_RETRIES = 3
    MIN_WAIT = 1  # seconds
    MAX_WAIT = 10  # seconds
    CIRCUIT_BREAKER_THRESHOLD = 5
    CIRCUIT_BREAKER_TIMEOUT = 60  # seconds

def with_retry(
    max_attempts: int = RetryConfig.MAX_RETRIES,
    retryable_exceptions: Tuple[Type[Exception], ...] = (Exception,)
):
    """Decorator for retrying async functions with exponential backoff"""
    return retry(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(
            multiplier=1,
            min=RetryConfig.MIN_WAIT,
            max=RetryConfig.MAX_WAIT
        ),
        retry=retry_if_exception_type(retryable_exceptions),
        before=before_log(logger, logging.WARNING),
        after=after_log(logger, logging.INFO),
        reraise=True
    )

class CircuitBreaker:
    """Circuit breaker for external service calls"""
    
    @circuit(failure_threshold=RetryConfig.CIRCUIT_BREAKER_THRESHOLD,
             recovery_timeout=RetryConfig.CIRCUIT_BREAKER_TIMEOUT)
    @with_retry()
    async def call_external_service(self, func: Callable, *args, **kwargs) -> Any:
        """Call external service with circuit breaker protection"""
        return await func(*args, **kwargs)

# Retry decorators for specific services
def retry_stt(func):
    """Retry decorator for STT service"""
    @functools.wraps(func)
    @with_retry(max_attempts=2)
    async def wrapper(*args, **kwargs):
        return await func(*args, **kwargs)
    return wrapper

def retry_tts(func):
    """Retry decorator for TTS service"""
    @functools.wraps(func)
    @with_retry(max_attempts=2)
    async def wrapper(*args, **kwargs):
        return await func(*args, **kwargs)
    return wrapper

def retry_llm(func):
    """Retry decorator for LLM service"""
    @functools.wraps(func)
    @with_retry(max_attempts=3)
    async def wrapper(*args, **kwargs):
        return await func(*args, **kwargs)
    return wrapper

def retry_db(func):
    """Retry decorator for database operations"""
    @functools.wraps(func)
    @with_retry(max_attempts=3, retryable_exceptions=(ConnectionError, TimeoutError))
    async def wrapper(*args, **kwargs):
        return await func(*args, **kwargs)
    return wrapper