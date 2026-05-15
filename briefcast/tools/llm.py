import logging
import os

import litellm

from briefcast.errors import LLMFailed
from briefcast.tools.retry import retry_call

logger = logging.getLogger(__name__)

# "responses/" prefix = OpenAI Responses API, which supports reasoning_effort.
_DEFAULT_MODEL = "openai/responses/gpt-5.4-mini"
# "medium" balances extraction quality vs token cost; "high" doubles cost for marginal gain.
_REASONING_EFFORT = "medium"

# Silently drop params unsupported by the resolved model (e.g. reasoning_effort
# when LLM_MODEL is set to a non-Responses-API provider).
litellm.drop_params = True

accumulated_llm_cost: float = 0.0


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

    def _call() -> str:
        try:
            response = litellm.completion(
                model=resolved_model,
                messages=messages,
                reasoning_effort=_REASONING_EFFORT,
            )
            usage = response.usage
            try:
                global accumulated_llm_cost
                cost = litellm.completion_cost(completion_response=response)
                accumulated_llm_cost += cost
                logger.info(
                    "LLM usage: %d prompt + %d completion tokens, ~$%.4f (%s)",
                    usage.prompt_tokens,
                    usage.completion_tokens,
                    cost,
                    resolved_model,
                )
            except Exception:
                logger.debug("LLM usage: %d total tokens (cost unavailable)", usage.total_tokens)
            return response.choices[0].message.content or ""
        except LLMFailed:
            raise
        except Exception as e:
            raise LLMFailed(f"LLM call failed: {e}") from e

    return retry_call(
        _call,
        (LLMFailed,),
        on_retry=lambda attempt, wait, exc: logger.warning("LLM retrying in %ds (attempt %d): %s", wait, attempt, exc),
    )
