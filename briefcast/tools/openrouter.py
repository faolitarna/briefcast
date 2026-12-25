from collections.abc import Generator
from contextlib import contextmanager

import httpx
from openrouter import OpenRouter, errors
from openrouter.utils import BackoffStrategy, RetryConfig

from briefcast.config import Settings, require_api_key
from briefcast.errors import BriefcastError, RequestRejected

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# The SDK requires backoff values, but they have no effect with the strategy "none".
# retry_call makes the retries, so each one is logged and the attempts do not multiply.
_NO_SDK_RETRIES = RetryConfig("none", BackoffStrategy(0, 0, 1, 0), False)

# Request timeout, gateway timeout, and the timeout of the edge network in front of OpenRouter.
# Source: the 504 and 524 errors in the SDK (openrouter.errors), and the HTTP standard for 408.
_TIMEOUT_STATUSES = frozenset({408, 504, 524})

# Besides 408, the only client error that can succeed on a second try.
_RATE_LIMIT_STATUS = 429

# What the user can do about a refused request. Other statuses use the default of RequestRejected.
_SOLUTIONS = {
    401: "Correct OPENROUTER_API_KEY in .env, then run the same command again.",
    402: "Add credits to your OpenRouter account, then run the same command again.",
}

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


@contextmanager
def openrouter_client(
    retryable_error: type[BriefcastError],
    timeout_seconds: int,
    timeout_error: type[BriefcastError] | None = None,
) -> Generator[OpenRouter]:
    """Yield an OpenRouter client, and turn the errors of its calls into briefcast errors.

    Args:
        retryable_error: Raised for a failure that can succeed on a second try.
        timeout_seconds: Longest wait for the server on each request.
        timeout_error: Raised for a timeout, if the caller must not retry it. Default: retryable_error.

    Raises:
        RequestRejected: For a failure that a second try cannot fix, such as 401 or 402.
    """
    timeout_error = timeout_error or retryable_error
    api_key = require_api_key(Settings())

    try:
        client = OpenRouter(
            api_key=api_key.get_secret_value(), retry_config=_NO_SDK_RETRIES, timeout_ms=timeout_seconds * 1000
        )
        with client:
            yield client
    except errors.OpenRouterError as err:
        message = f"OpenRouter answered {err.status_code}: {err.message}"
        if err.status_code in _TIMEOUT_STATUSES:
            raise timeout_error(message) from err
        is_client_error = 400 <= err.status_code < 500
        if is_client_error and err.status_code != _RATE_LIMIT_STATUS:
            raise RequestRejected(message, solution=_SOLUTIONS.get(err.status_code)) from err
        raise retryable_error(message) from err
    except httpx.TimeoutException as err:
        raise timeout_error(f"OpenRouter did not answer within {timeout_seconds} s") from err
    # StreamError: the SDK cannot build its own error from a speech answer with an error status and no body.
    except (httpx.RequestError, httpx.StreamError, errors.NoResponseError) as err:
        raise retryable_error(f"No usable answer from OpenRouter: {err}") from err
