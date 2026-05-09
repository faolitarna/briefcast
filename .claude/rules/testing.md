---
paths:
  - "tests/**"
---

# Testing conventions

## General
- Use pytest with plain functions (no unittest classes)
- Mock all external API calls — never hit real APIs in tests
- Use `unittest.mock.patch` for mocking external dependencies in `briefcast/tools/`

## Pipeline tests
- Test tool functions in isolation by passing inputs and asserting outputs
- Test full pipeline flow with all external calls mocked
- Test conditional logic (e.g. translation skipped when languages match)

## Fixtures
- Create reusable state fixtures in `tests/conftest.py`
- Include sample transcript, sample highlights, etc.
