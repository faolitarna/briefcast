# Briefcast Project Agents

Project-specific rules. Shared agents in `.dev-agents/agents/`. Project agents in `.agents/agents/`.

## Project rules

### Tier split
- Tier 0 — deterministic code (parsing, validation, data models)
- Tier 1 — deterministic + tool calls (external I/O: yt-dlp, ElevenLabs, ffmpeg)
- Tier 2 — LLM reasoning (highlight extraction, translation via LiteLLM)

### Layer boundaries
- `main.py` — CLI entry point only
- `briefcast/pipeline.py` — orchestration (state machine, step transitions)
- `briefcast/tools/` — all external I/O (one file per service)
- `briefcast/models.py` — dataclasses / structured data
- No LLM calls outside `briefcast/tools/llm.py`
- No ElevenLabs calls outside `briefcast/tools/elevenlabs.py`
- No ffmpeg calls outside `briefcast/tools/ffmpeg.py`

### Caching
All intermediate outputs (transcript JSON, chapter scripts, per-chapter MP3s) cache to `./tmp/`. Reuse on re-run. Never skip cache in production paths.

### Error handling
Follow the Failure Taxonomy in `specs/briefcast-project-spec.md`. Retryable errors use exponential backoff (max 4 attempts). Non-retryable errors halt immediately — no silent skips.

## Workflow

Default: `specs-facilitator -> specs-developer -> feature-developer -> feature-tester -> code-reviewer -> documentation-developer -> commit`

## Agent inventory

Shared (in `.dev-agents/agents/`):
- specs-facilitator — clarify spec drafts
- specs-developer — write bounded implementation specs
- feature-developer — implement one bounded spec step
- feature-tester — write focused tests for changed behavior
- code-reviewer — review changed scope before commit
- documentation-developer — add minimal code documentation

Project-specific (in `.agents/agents/`):
<!-- none yet -->

## Lookup precedence

LLM checks `.agents/agents/<name>/` before `.dev-agents/agents/<name>/`. Local override wins.
