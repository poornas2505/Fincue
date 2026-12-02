"""Helpers for reporting unexpected errors without leaking their details."""
import logging
import uuid


def log_error_reference(logger: logging.Logger, message: str, exc: BaseException) -> str:
    """Log an unexpected error with its traceback and return a short reference.

    Text from Plaid, the database or Google can contain request IDs, SQL and
    configuration. It goes to the server log only. The client gets a fixed
    message plus this reference, which finds the matching log line.
    """
    reference = uuid.uuid4().hex[:12]
    logger.error("%s [ref %s]", message, reference, exc_info=exc)
    return reference
