import logging
import time

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.monitoring.metrics import active_connections, error_counter, request_counter, request_duration
from app.services.redis_service import RedisService

logger = logging.getLogger(__name__)
redis_service = RedisService()


def _client_identifier(request: Request) -> str:
    """Prefer the Twilio caller number; otherwise the real client IP (X-Forwarded-For
    first hop when behind a reverse proxy), falling back to the socket address."""
    try:
        # Read the cached form without double-consuming the body.
        form = getattr(request, "_form", None)
        if form is None:
            form = None
        from_value = request.headers.get("X-Twilio-From") or request.headers.get("From")
        if form and "From" in form:
            from_value = form.get("From")
        if from_value:
            return f"caller:{from_value}"
    except Exception:
        pass

    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return f"ip:{forwarded.split(',')[0].strip()}"
    if request.client:
        return f"ip:{request.client.host}"
    return "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Rate limits the voice/webhook endpoints per caller (20 calls/hour)."""

    async def dispatch(self, request: Request, call_next):
        if "/voice/" in request.url.path or "/webhook/" in request.url.path:
            try:
                await request.form()  # ensure form is parsed for _client_identifier
            except Exception:
                pass
            client_id = _client_identifier(request)
            allowed = await redis_service.check_rate_limit(client_id, max_calls=20, window=3600)
            if not allowed:
                from starlette.responses import JSONResponse

                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests. Please try again later."},
                )
        return await call_next(request)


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
            request_duration.labels(method=request.method, endpoint=request.url.path).observe(duration)
            return response
        except Exception as e:
            error_counter.labels(endpoint=request.url.path, error_type=type(e).__name__).inc()
            logger.error(f"Error: {str(e)}", exc_info=True)
            raise


class MetricsMiddleware(BaseHTTPMiddleware):
    """Tracks active in-flight connections."""

    async def dispatch(self, request: Request, call_next):
        active_connections.inc()
        try:
            return await call_next(request)
        finally:
            active_connections.dec()
