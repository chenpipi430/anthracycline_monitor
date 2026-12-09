"""Decorators for clinical calculation auditing and timing."""

import logging
import time
from collections.abc import Callable
from functools import wraps

logger = logging.getLogger(__name__)


def audit_clinical_calc[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    """Record execution duration for clinical calculation functions."""

    @wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        start = time.perf_counter()
        result = func(*args, **kwargs)
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "[AUDIT] %s completed in %.3f ms",
            func.__name__,
            elapsed_ms,
        )
        return result

    return wrapper
