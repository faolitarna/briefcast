# Decision Log

Record here when: a decision constrains future phases, establishes a cross-cutting pattern, or deviates from the project spec.

| Date | ID | Decision | Context | Spec Impact |
|------|----|----------|---------|-------------|
| 2026-05-09 | DEC-001 | Extractor output type: `list[Chapter]` dataclass | Typed contract ripples into TTS and translation; changing it later breaks multiple steps | All steps that consume extractor output |
| 2026-05-09 | DEC-002 | Retry logic lives inside each tool (for example `tools/tts.py`), not in orchestration | Avoids scattering retry at call sites | All tool modules. DEC-004 changes this for `tools/llm.py` |
| 2026-05-09 | DEC-003 | Replaced: one call now selects the quotes and writes the chapters. Original decision: two-call extraction, quotes first, then synthesis | Original context: one-call is cheaper but weaker grounding; two-call enforces evidence-first principle from spec; doubles LLM cost per run | `tools/highlight_extractor.py` |
| 2026-12-22 | DEC-004 | The highlight extractor retries the LLM call, not `call_llm` (changes DEC-002 for `tools/llm.py`) | An answer that fails the checks must be retried too, and one retry loop keeps the limit at 4 attempts | `tools/llm.py`, `tools/highlight_extractor.py` |
| 2026-12-22 | DEC-005 | Transcription sends the whole audio in one request and does not retry a timeout | A too-long podcast times out on every attempt, and each attempt might be billed | `tools/transcription.py`; #11 (Support podcasts longer than about 75 minutes) must split longer audio |
