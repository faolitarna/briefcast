# Step: 2a — LLM Infrastructure

## Status
ready

## Goal
`call_llm()` callable with retry. `LLMFailed` and `NoHighlightsFound` registered in error taxonomy.

## Decisions
- Retry follows same pattern as `elevenlabs.py`: `_RETRY_WAITS = [5, 15, 30]`, 4 attempts total
- Model resolved from `LLM_MODEL` env var; default `openai/gpt-5.4-mini`
- `call_llm` returns raw content string — no JSON parsing (caller's responsibility)
- Raises `LLMFailed` on any LiteLLM exception after retries exhausted
- LiteLLM reads provider API keys from env vars (e.g. `OPENAI_API_KEY`); document in `.env.template` and `README.md`

## Open questions
- None

## Inputs
- `messages: list[dict]` — OpenAI-format message list
- `LLM_MODEL` env var (optional)

## Outputs
- Content string from `response.choices[0].message.content`

## Files
- `briefcast/errors.py`: change — add `LLMFailed`, `NoHighlightsFound`
- `briefcast/tools/llm.py`: create — LiteLLM wrapper with retry
- `pyproject.toml`: change — add `litellm` dependency
- `.env.template`: change — add `LLM_MODEL` and `OPENAI_API_KEY` env vars
- `README.md`: change — document `OPENAI_API_KEY` and `LLM_MODEL` in setup instructions

## Data contracts

**`call_llm(messages, model=None) -> str`**
- `messages`: list of `{"role": str, "content": str}` dicts
- `model`: overrides env var when provided
- Returns: content string on success
- Raises: `LLMFailed(reason)` after 4 failed attempts

**New errors in `briefcast/errors.py`:**
- `LLMFailed` — LLM API error; retryable
- `NoHighlightsFound` — zero actionable insights; non-retryable

## Workflow
1. Check module-level `_RETRY_WAITS = [5, 15, 30]`
2. Resolve model: argument → `LLM_MODEL` env var → `"openai/gpt-5.4-mini"`
3. Loop up to 4 attempts; sleep `_RETRY_WAITS[attempt-1]` before each retry
4. Call `litellm.completion(model=model, messages=messages)`
5. On success: return `response.choices[0].message.content`
6. On any exception: store as `last_error`, continue loop
7. After loop exhausted: raise `LLMFailed` with `last_error` message

## Tier split
- Tier 0: error class definitions in `errors.py`, model resolution logic
- Tier 1: `call_llm()` — external I/O via LiteLLM with retry
- Tier 2: n/a (this step provides infrastructure only; reasoning happens in step-2b)

## Failure modes
- LiteLLM exception on all 4 attempts: raise `LLMFailed("LLM call failed after 4 attempts")`
- Empty content string: return as-is (caller validates)

## Acceptance criteria
- [ ] `LLMFailed` and `NoHighlightsFound` exist in `briefcast/errors.py`
- [ ] `call_llm(messages)` returns content string on success
- [ ] Retries up to 4 times with waits matching `_RETRY_WAITS`
- [ ] Raises `LLMFailed` after 4 failures
- [ ] `LLM_MODEL` env var overrides default model
- [ ] No external API calls in tests (LiteLLM mocked)

## Out of scope
- JSON parsing of LLM responses
- Prompt construction
- Translation
- Quota checks (ElevenLabs only; LLM has no free-tier quota to check proactively)
