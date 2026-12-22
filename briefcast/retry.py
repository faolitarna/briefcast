import time
from collections.abc import Callable, Sequence

# 5 + 15 + 30 = 50s total backoff; stays well under the 2-min budget from spec.
_DEFAULT_WAITS = (5, 15, 30)


def retry_call[T](
    fn: Callable[[], T],
    retryable_exc: tuple[type[Exception], ...],
    *,
    waits: Sequence[int] = _DEFAULT_WAITS,
    on_retry: Callable[[int, int, Exception], None] | None = None,
) -> T:
    """Call fn() once immediately, then retry on retryable_exc after each wait in waits.

    on_retry receives the number of the next attempt, the wait before it, and the error.
    Non-retryable exceptions propagate immediately without retrying.
    """
    for next_attempt, wait in enumerate(waits, start=2):
        try:
            return fn()
        except retryable_exc as err:
            if on_retry:
                on_retry(next_attempt, wait, err)
            time.sleep(wait)

    # No wait is left, so an error of this last attempt goes to the caller.
    return fn()
