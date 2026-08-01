from prometheus_client import Counter, Histogram, Gauge, Info, generate_latest, REGISTRY
from prometheus_fastapi_instrumentator import Instrumentator
from fastapi import FastAPI
import time

# Request metrics
request_counter = Counter(
    'flexvoice_requests_total',
    'Total number of requests',
    ['method', 'endpoint', 'status']
)

request_duration = Histogram(
    'flexvoice_request_duration_seconds',
    'Request duration in seconds',
    ['method', 'endpoint'],
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0]
)

# Call metrics
calls_total = Counter(
    'flexvoice_calls_total',
    'Total number of phone calls',
    ['status']  # answered, completed, failed
)

call_duration = Histogram(
    'flexvoice_call_duration_seconds',
    'Call duration in seconds',
    buckets=[30, 60, 120, 300, 600, 1800]
)

# AI metrics
llm_response_time = Histogram(
    'flexvoice_llm_response_seconds',
    'LLM response time in seconds',
    buckets=[0.5, 1.0, 2.0, 5.0, 10.0]
)

tts_generation_time = Histogram(
    'flexvoice_tts_generation_seconds',
    'TTS generation time in seconds',
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0]
)

stt_transcription_time = Histogram(
    'flexvoice_stt_transcription_seconds',
    'STT transcription time in seconds',
    buckets=[0.5, 1.0, 2.0, 5.0, 10.0]
)

# Business metrics
appointments_booked = Counter(
    'flexvoice_appointments_booked_total',
    'Total number of appointments booked',
    ['type']  # service, test_drive, consultation
)

customers_created = Counter(
    'flexvoice_customers_created_total',
    'Total number of new customers created'
)

# System metrics
active_connections = Gauge(
    'flexvoice_active_connections',
    'Number of active connections'
)

redis_operations = Counter(
    'flexvoice_redis_operations_total',
    'Total Redis operations',
    ['operation']  # read, write, delete
)

database_operations = Counter(
    'flexvoice_database_operations_total',
    'Total database operations',
    ['operation']  # select, insert, update, delete
)

# Error metrics
error_counter = Counter(
    'flexvoice_errors_total',
    'Total number of errors',
    ['endpoint', 'error_type']
)

circuit_breaker_trips = Counter(
    'flexvoice_circuit_breaker_trips_total',
    'Number of circuit breaker trips',
    ['service']
)

# Service health
service_health = Gauge(
    'flexvoice_service_health',
    'Service health status (1=healthy, 0=unhealthy)',
    ['service']
)

def setup_metrics(app: FastAPI):
    """Setup metrics collection for FastAPI app"""
    # Initialize Prometheus FastAPI instrumentator
    instrumentator = Instrumentator(
        should_group_status_codes=False,
        should_ignore_untemplated=True,
        should_respect_env_var=True,
        should_instrument_requests_inprogress=True,
        excluded_handlers=[
            "/health",
            "/metrics",
            "/docs",
            "/openapi.json"
        ],
        inprogress_name="flexvoice_http_requests_inprogress",
        inprogress_labels=True,
    )
    
    instrumentator.instrument(app).expose(app, endpoint="/metrics")
    
    # Set service health to 1 (healthy)
    service_health.labels(service="flexvoice").set(1)