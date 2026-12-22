import logging
import os
from typing import Any, Literal

from openrouter.components import (
    ChatFormatJSONSchemaConfig,
    ChatJSONSchemaConfig,
    ChatRequestReasoning,
    ChatUserMessage,
    ProviderPreferences,
)

from briefcast.errors import LLMFailed
from briefcast.models import LLMResult
from briefcast.tools.openrouter import openrouter_client

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# OpenRouter model ID: https://openrouter.ai/anthropic/claude-sonnet-5.6
_DEFAULT_MODEL = "anthropic/claude-sonnet-5.6"
# "medium" balances extraction quality vs token cost.
_REASONING_EFFORT: Literal["medium"] = "medium"
# Reasoning over a long transcript can take more than a minute.
_TIMEOUT_SECONDS = 180

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def call_llm(prompt: str, response_schema: dict[str, Any]) -> LLMResult:
    """Call the LLM once through OpenRouter. The caller makes the retries.

    Args:
        prompt: Sent as one user message.
        response_schema: JSON Schema that OpenRouter enforces on the answer.

    Raises:
        LLMFailed: The call failed, and a second try can succeed.
        RequestRejected: The call failed, and a second try cannot succeed.
    """
    model = os.environ.get("LLM_MODEL") or _DEFAULT_MODEL

    with openrouter_client(LLMFailed, _TIMEOUT_SECONDS) as client:
        response = client.chat.send(
            model=model,
            messages=[ChatUserMessage(role="user", content=prompt)],
            reasoning=ChatRequestReasoning(effort=_REASONING_EFFORT),
            response_format=ChatFormatJSONSchemaConfig(
                type="json_schema",
                json_schema=ChatJSONSchemaConfig(name="response", strict=True, schema_=response_schema),
            ),
            # Without this, OpenRouter can pick a provider that ignores the schema.
            provider=ProviderPreferences(require_parameters=True),
        )

    content = response.choices[0].message.content if response.choices else None
    # The SDK types also allow a list of images or files, which this request cannot produce.
    text = content if isinstance(content, str) else ""

    usage = response.usage
    if usage is None or not isinstance(usage.cost, float | int):
        logger.warning("OpenRouter reported no cost for the LLM call (%s)", model)
        return LLMResult(content=text, cost=0.0)

    logger.info(
        "LLM usage: %d prompt + %d completion tokens, $%.4f (%s)",
        usage.prompt_tokens,
        usage.completion_tokens,
        usage.cost,
        model,
    )
    return LLMResult(content=text, cost=usage.cost)
