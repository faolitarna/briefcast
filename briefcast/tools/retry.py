import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

_DEFAULT_WAITS = [5, 15, 30]


def retry_call(
    fn: Callable[[], T],
    retryable_exc: tuple[type[Exception], ...],
    *,
    waits: list[int] | None = None,
    on_retry: Callable[[int, int, Exception], None] | None = None,
) -> T:
    if waits is None:
        waits = _DEFAULT_WAITS

    last_error: Exception | None = None

    for attempt, wait in enumerate([0] + waits, start=1):
        if wait:
            if on_retry and last_error:
                on_retry(attempt, wait, last_error)
            time.sleep(wait)
        try:
            return fn()
        except retryable_exc as e:
            last_error = e

    assert last_error is not None  # loop always runs at least once
    raise last_error
