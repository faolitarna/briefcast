import os

import litellm

from briefcast.errors import LLMFailed
from briefcast.retry import retry_call

_DEFAULT_MODEL = "openai/responses/gpt-5.4-mini"
_REASONING_EFFORT = "medium"
_RETRY_WAITS = [5, 15, 30]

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

    def _call():
        response = litellm.completion(
            model=resolved_model,
            messages=messages,
            reasoning_effort=_REASONING_EFFORT,
        )
        return response.choices[0].message.content or ""

    try:
        return retry_call(
            _call,
            (Exception,),
            waits=_RETRY_WAITS,
            on_retry=lambda attempt, wait, err: None,
        )
    except Exception as e:
        raise LLMFailed(f"LLM call failed after {1 + len(_RETRY_WAITS)} attempts: {e}") from e
