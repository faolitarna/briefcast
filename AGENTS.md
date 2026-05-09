# Project Agents

<!-- PROJECT: replace this header with your project name -->

Project-specific rules. Shared agents in `.agents/agents/`. Project overrides in `.agents-local/agents/`.

## Project rules

<!-- PROJECT: define project-specific architecture rules here.
     Examples (uncomment + customize as needed):

     ## Tier split
     - Tier 0 = deterministic code (parsing, validation, CRUD)
     - Tier 1 = deterministic + tool calls (external I/O)
     - Tier 2 = LLM reasoning

     ## Layer boundaries
     - CLI = entry point
     - workflows = orchestration
     - tools = I/O + deterministic logic
     - models = structured data
     - agents = LLM prompt + output contract
-->

## Workflow

Default: `specs-facilitator -> specs-developer -> feature-developer -> feature-tester -> code-reviewer -> documentation-developer -> commit`

## Agent inventory

Shared (in `.agents/agents/`):
- specs-facilitator — clarify spec drafts
- specs-developer — write bounded implementation specs
- feature-developer — implement one bounded spec step
- feature-tester — write focused tests for changed behavior
- code-reviewer — review changed scope before commit
- documentation-developer — add minimal code documentation

Project-specific (in `.agents-local/agents/`):
<!-- PROJECT: list any project-specific agents here -->

## Lookup precedence

LLM checks `.agents-local/agents/<name>/` before `.agents/agents/<name>/`. Local override wins.
