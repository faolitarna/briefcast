import time
from collections.abc import Callable, Sequence
from typing import TypeVar

T = TypeVar("T")

# 5 + 15 + 30 = 50s total backoff; stays well under the 2-min budget from spec.
_DEFAULT_WAITS = (5, 15, 30)


def retry_call(
    fn: Callable[[], T],
    retryable_exc: tuple[type[Exception], ...],
    *,
    waits: Sequence[int] | None = None,
    on_retry: Callable[[int, int, Exception], None] | None = None,
) -> T:
    """Call fn() once immediately, then retry on retryable_exc after each wait in waits.

    Non-retryable exceptions propagate immediately without retrying.
    """
    if waits is None:
        waits = _DEFAULT_WAITS

    last_error: Exception | None = None

    # Prepend 0 so first attempt runs without delay; subsequent attempts sleep.
    for attempt, wait in enumerate([0, *waits], start=1):
        if wait:
            if on_retry and last_error:
                on_retry(attempt, wait, last_error)
            time.sleep(wait)
        try:
            return fn()
        except retryable_exc as e:
            last_error = e

    if last_error is None:
        raise RuntimeError("retry_call: no attempts were made")
    raise last_error
