import logging
import time

from fastapi import HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware

from app.monitoring.metrics import (
    active_connections,
    error_counter,
    request_counter,
    request_duration,
)
from app.services.redis_service import redis_service

logger = logging.getLogger(__name__)


def _client_identifier(request: Request) -> str:
    """Prefer the Twilio caller number; otherwise the real client IP (X-Forwarded-For
    first hop when behind a reverse proxy), falling back to the socket address.

    NOTE: must only be called after the form is parsed (the route dependencies parse
    it and cache it on request._form). Never read the body inside a middleware —
    BaseHTTPMiddleware would consume it and the route would see an empty body.
    """
    form = getattr(request, "_form", None)
    from_value = request.headers.get("X-Twilio-From")
    if form and "From" in form:
        from_value = form.get("From")
    if from_value:
        return f"caller:{from_value}"

    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return f"ip:{forwarded.split(',')[0].strip()}"
    if request.client:
        return f"ip:{request.client.host}"
    return "unknown"


async def rate_limit(request: Request) -> None:
    """FastAPI dependency: rate limit the voice/webhook endpoints per caller (20/hr).

    Runs as a dependency (not middleware) so the form is parsed once and cached on
    request._form — the Twilio signature check and route handlers reuse the same
    parsed body instead of the body being consumed by a middleware.
    """
    client_id = _client_identifier(request)
    allowed = await redis_service.check_rate_limit(client_id, max_calls=20, window=3600)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please try again later.",
        )


class LoggingMiddleware(BaseHTTPMiddleware):
    """Request/response logging and Prometheus request metrics."""

    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        logger.info(f"Request: {request.method} {request.url.path}")

        try:
            response = await call_next(request)
            duration = time.time() - start_time
            logger.info(
                f"Response: {response.status_code} | Duration: {duration:.3f}s | Path: {request.url.path}"
            )
            request_counter.labels(
                method=request.method,
                endpoint=request.url.path,
                status=response.status_code,
            ).inc()
            request_duration.labels(
                method=request.method, endpoint=request.url.path
            ).observe(duration)
            return response
        except Exception as e:
            error_counter.labels(
                endpoint=request.url.path, error_type=type(e).__name__
            ).inc()
            logger.exception("Error")
            raise


class MetricsMiddleware(BaseHTTPMiddleware):
    """Tracks active in-flight connections."""

    async def dispatch(self, request: Request, call_next):
        active_connections.inc()
        try:
            return await call_next(request)
        finally:
            active_connections.dec()
