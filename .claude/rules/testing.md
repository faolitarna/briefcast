---
paths:
  - "tests/**"
---

# Testing conventions

## General
- Use pytest with plain functions (no unittest classes)
- Mock all external API calls — never hit real APIs in tests
- Use `unittest.mock.patch` for mocking external dependencies in `briefcast/tools/`

## Node tests
- Test node functions in isolation by passing a state dict and asserting the returned update dict
- No LangGraph framework needed for unit tests — nodes are plain functions

## Graph tests
- Test full pipeline flow with all external calls mocked
- Verify state transitions between nodes
- Test conditional edges (e.g. translation skipped when languages match)

## Fixtures
- Create reusable state fixtures in `tests/conftest.py`
- Include sample transcript, sample highlights, etc.
