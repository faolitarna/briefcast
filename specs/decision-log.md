# Decision Log

Record here when: a decision constrains future phases, establishes a cross-cutting pattern, or deviates from the project spec. Implementation details that affect only one step belong in that step's `Decisions` section, not here.

| Date | ID | Decision | Context | Spec Impact |
|------|----|----------|---------|-------------|
| 2026-05-09 | DEC-001 | Extractor output type: `list[Chapter]` dataclass | Typed contract ripples into TTS (Phase 3) and translation (Phase 4); changing it later breaks multiple steps | All Phase 3+ steps that consume extractor output |
| 2026-05-09 | DEC-002 | Retry logic lives inside each tool (`tools/llm.py`, `tools/elevenlabs.py`), not in orchestration | Avoids scattering retry at call sites; consistent with existing `elevenlabs.py` pattern; Phase 5 hardening works within tool layer | All tool modules; `step-2a.md` |
| 2026-05-09 | DEC-003 | Two-call extraction: quotes first, then synthesis | One-call is cheaper but weaker grounding; two-call enforces evidence-first principle from spec; doubles LLM cost per run | `step-2b.md`; revisit if cost becomes a problem |
| 2026-12-22 | DEC-004 | The highlight extractor retries the LLM call, not `call_llm` (changes DEC-002 for `tools/llm.py`) | An answer that fails the checks must be retried too, and one retry loop keeps the limit at 4 attempts | `tools/llm.py`, `tools/highlight_extractor.py` |
| 2026-12-22 | DEC-005 | Transcription sends the whole audio in one request and does not retry a timeout | A too-long podcast times out on every attempt, and each attempt might be billed | `tools/transcription.py`; Phase 6 must split audio longer than roughly 75 minutes |
