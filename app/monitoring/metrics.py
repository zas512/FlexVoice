from fastapi import FastAPI
from prometheus_client import Counter, Gauge, Histogram
from prometheus_fastapi_instrumentator import Instrumentator

# Request metrics
request_counter = Counter(
    "flexvoice_requests_total",
    "Total number of requests",
    ["method", "endpoint", "status"],
)

request_duration = Histogram(
    "flexvoice_request_duration_seconds",
    "Request duration in seconds",
    ["method", "endpoint"],
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0],
)

# Call metrics
calls_total = Counter(
    "flexvoice_calls_total",
    "Total number of phone calls",
    ["status"],  # answered, completed, failed
)

call_duration = Histogram(
    "flexvoice_call_duration_seconds",
    "Call duration in seconds",
    buckets=[30, 60, 120, 300, 600, 1800],
)

# Business metrics
appointments_booked = Counter(
    "flexvoice_appointments_booked_total",
    "Total number of appointments booked",
    ["type"],  # service, test_drive, consultation
)

customers_created = Counter(
    "flexvoice_customers_created_total", "Total number of new customers created"
)

# System metrics
active_connections = Gauge(
    "flexvoice_active_connections", "Number of active connections"
)

# Error metrics
error_counter = Counter(
    "flexvoice_errors_total", "Total number of errors", ["endpoint", "error_type"]
)

# Service health
service_health = Gauge(
    "flexvoice_service_health",
    "Service health status (1=healthy, 0=unhealthy)",
    ["service"],
)


def setup_metrics(app: FastAPI):
    """Setup metrics collection for FastAPI app"""
    # Initialize Prometheus FastAPI instrumentator
    instrumentator = Instrumentator(
        should_group_status_codes=False,
        should_ignore_untemplated=True,
        should_respect_env_var=False,
        should_instrument_requests_inprogress=True,
        excluded_handlers=["/health", "/metrics", "/docs", "/openapi.json"],
        inprogress_name="flexvoice_http_requests_inprogress",
        inprogress_labels=True,
    )

    instrumentator.instrument(app).expose(app, endpoint="/metrics")

    # Readiness probes report the current state of required dependencies.
