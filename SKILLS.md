# Project Skills

Skills are reusable procedural knowledge loaded on-demand when task matches.

Shared in `.dev-agents/skills/`, project-specific in `.agents/skills/`.

## Available skills

Shared:
- `prompt-review` (`.dev-agents/skills/prompt-review/SKILL.md`) — when authoring or reviewing LLM prompt files
- `specs-management` (`.dev-agents/skills/specs-management/SKILL.md`) — generic spec management

## Lookup precedence

LLM checks `.agents/skills/<name>/` before `.dev-agents/skills/<name>/`. Local override wins.
