---
name: check-spec
description: Reviews current implementation progress against the Briefcast project specification and reports gaps, completed items, and next steps.
user-invocable: true
---

# Check Spec

Review the current state of the codebase against the project specification.

## Instructions

1. Read `specs/briefcast-project-spec.md` to understand all requirements
2. Explore the current codebase to identify what has been implemented
3. Compare implementation against:
   - Components table (Downloader, Transcriber, Highlight Extractor, Translator, TTS Synthesiser, Audio Assembler, Orchestrator)
   - Success criteria checklist
   - Constraints & assumptions
4. Report:
   - **Done**: components/criteria fully implemented
   - **Partial**: started but incomplete
   - **Not started**: no implementation yet
   - **Suggested next step**: what to build next based on dependencies
