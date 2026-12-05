from __future__ import annotations

import random
import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


class RetryDeadlineExceeded(TimeoutError):
    """The retry window ended while the operation was still failing."""


def retry_with_backoff(
    operation: Callable[[], T],
    *,
    is_retryable: Callable[[Exception], bool],
    deadline_seconds: float,
    base_delay_seconds: float = 0.1,
    max_delay_seconds: float = 3.2,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    random_value: Callable[[], float] = random.random,
) -> T:
    if deadline_seconds < 0 or base_delay_seconds < 0 or max_delay_seconds < 0:
        raise ValueError("retry durations cannot be negative")
    deadline = clock() + deadline_seconds
    attempt = 0
    last_error: Exception | None = None

    while True:
        if attempt and clock() >= deadline:
            raise RetryDeadlineExceeded("retry deadline exceeded") from last_error
        try:
            return operation()
        except Exception as error:
            if not is_retryable(error):
                raise
            last_error = error
            remaining = deadline - clock()
            if remaining <= 0:
                raise RetryDeadlineExceeded("retry deadline exceeded") from error

            ceiling = min(max_delay_seconds, base_delay_seconds * (2**attempt))
            jitter = random_value()
            if not 0 <= jitter <= 1:
                raise ValueError("random_value must return a number between 0 and 1")
            delay = min(ceiling * jitter, remaining)
            sleep(delay)
            attempt = min(attempt + 1, 32)
