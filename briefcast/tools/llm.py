import os
import time

import litellm

from briefcast.errors import LLMFailed

_RETRY_WAITS = [5, 15, 30]  # seconds between attempts; max 4 attempts, ~50s total

_DEFAULT_MODEL = "openai/responses/gpt-5.4-mini"
_REASONING_EFFORT = "medium"

# Silently drop params unsupported by the resolved model (e.g. reasoning_effort
# when LLM_MODEL is set to a non-Responses-API provider).
litellm.drop_params = True


def call_llm(messages: list[dict], model: str | None = None) -> str:
    """Call the LLM via LiteLLM with exponential-backoff retry.

    Args:
        messages: OpenAI-format message list — [{"role": str, "content": str}, ...]
        model: LiteLLM model string; overrides LLM_MODEL env var when provided.

    Returns:
        Raw content string from the first response choice.

    Raises:
        LLMFailed: After 4 failed attempts.
    """
    resolved_model = model or os.environ.get("LLM_MODEL") or _DEFAULT_MODEL
    last_error: Exception | None = None

    for _, wait in enumerate([0] + _RETRY_WAITS):
        if wait:
            time.sleep(wait)
        try:
            response = litellm.completion(
                model=resolved_model,
                messages=messages,
                reasoning_effort=_REASONING_EFFORT,
            )
            return response.choices[0].message.content or ""
        except Exception as e:  # noqa: BLE001 — LiteLLM raises provider-specific types with no common base
            last_error = e

    raise LLMFailed(f"LLM call failed after 4 attempts: {last_error}") from last_error
