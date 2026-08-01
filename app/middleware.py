from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from app.services.redis_service import RedisService
from app.monitoring.metrics import (
    request_counter,
    request_duration,
    active_connections,
    error_counter
)
import time
import logging

logger = logging.getLogger(__name__)
redis_service = RedisService()

class RateLimitMiddleware(BaseHTTPMiddleware):
    """Rate limiting middleware"""
    
    async def dispatch(self, request: Request, call_next):
        # Only rate limit voice endpoints
        if "/voice/" in request.url.path or "/webhook/" in request.url.path:
            # Get client IP or phone number
            client_id = request.client.host
            
            # Check rate limit
            allowed = await redis_service.check_rate_limit(
                client_id,
                max_calls=20,  # 20 calls per hour
                window=3600
            )
            
            if not allowed:
                raise HTTPException(
                    status_code=429,
                    detail="Too many requests. Please try again later."
                )
        
        response = await call_next(request)
        return response

class LoggingMiddleware(BaseHTTPMiddleware):
    """Request/Response logging middleware"""
    
    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        
        # Log request
        logger.info(f"Request: {request.method} {request.url.path}")
        
        try:
            response = await call_next(request)
            
            # Calculate duration
            duration = time.time() - start_time
            
            # Log response
            logger.info(
                f"Response: {response.status_code} | "
                f"Duration: {duration:.3f}s | "
                f"Path: {request.url.path}"
            )
            
            # Update metrics
            request_counter.labels(
                method=request.method,
                endpoint=request.url.path,
                status=response.status_code
            ).inc()
            
            request_duration.labels(
                method=request.method,
                endpoint=request.url.path
            ).observe(duration)
            
            return response
            
        except Exception as e:
            error_counter.labels(
                endpoint=request.url.path,
                error_type=type(e).__name__
            ).inc()
            logger.error(f"Error: {str(e)}", exc_info=True)
            raise

class MetricsMiddleware(BaseHTTPMiddleware):
    """Track active connections"""
    
    async def dispatch(self, request: Request, call_next):
        active_connections.inc()
        try:
            response = await call_next(request)
            return response
        finally:
            active_connections.dec()