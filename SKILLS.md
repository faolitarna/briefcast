# Project Skills

Skills are reusable procedural knowledge loaded on-demand when task matches.

Shared in `.agents/skills/`, project-specific in `.agents-local/skills/`.

## Available skills

Shared:
- `prompt-review` (`.agents/skills/prompt-review/SKILL.md`) — when authoring or reviewing LLM prompt files
- `specs-management` (`.agents/skills/specs-management/SKILL.md`) — generic spec management; project must configure `SPECS_DIR`

Project-specific:
<!-- PROJECT: list any project-specific skills here.
     Example:
     - `specs-management` override (`.agents-local/skills/specs-management/SKILL.md`) — uses SPECS_DIR=specs/
-->

## Lookup precedence

LLM checks `.agents-local/skills/<name>/` before `.agents/skills/<name>/`. Local override wins.
