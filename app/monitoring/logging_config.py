import logging
import structlog
from pythonjsonlogger import jsonlogger
import sys
from datetime import datetime
import os
from logging.handlers import RotatingFileHandler

def setup_logging():
    """Configure structured logging for the application"""
    
    # Create logs directory if it doesn't exist
    os.makedirs("logs", exist_ok=True)
    
    # Configure standard logging
    log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    json_format = '%(asctime)s %(name)s %(levelname)s %(message)s'
    
    # Root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    
    # Console handler (human-readable)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.DEBUG)
    console_formatter = logging.Formatter(log_format)
    console_handler.setFormatter(console_formatter)
    root_logger.addHandler(console_handler)
    
    # File handler (JSON format for log aggregation)
    file_handler = RotatingFileHandler(
        "logs/flexvoice.log",
        maxBytes=10485760,  # 10MB
        backupCount=10
    )
    file_handler.setLevel(logging.INFO)
    json_formatter = jsonlogger.JsonFormatter(json_format)
    file_handler.setFormatter(json_formatter)
    root_logger.addHandler(file_handler)
    
    # Error file handler
    error_handler = RotatingFileHandler(
        "logs/flexvoice_errors.log",
        maxBytes=10485760,
        backupCount=5
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(json_formatter)
    root_logger.addHandler(error_handler)
    
    # Configure structlog
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    
    # Set levels for third-party loggers
    logging.getLogger("twilio").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    
    return structlog.get_logger()

# Create logger instance
logger = setup_logging()

# Context logger for adding extra fields
class ContextLogger:
    @staticmethod
    def get_logger(**context):
        return logger.bind(**context)

# Call-specific logger
def _mask_phone(phone_number: str) -> str:
    """Mask all but the last four digits to keep PII out of plaintext logs."""
    digits = "".join(ch for ch in (phone_number or "") if ch.isdigit())
    if len(digits) <= 4:
        return "***"
    return f"***{digits[-4:]}"


def get_call_logger(call_sid: str, phone_number: str = None):
    """Get logger with call context (phone number is masked)."""
    context = {"call_sid": call_sid}
    if phone_number:
        context["phone_number"] = _mask_phone(phone_number)
    return ContextLogger.get_logger(**context)