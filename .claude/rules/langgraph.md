---
paths:
  - "briefcast/graph.py"
  - "briefcast/nodes/**"
  - "briefcast/state.py"
---

# LangGraph conventions for this project

## State
- Define state as a single `TypedDict` in `briefcast/state.py`
- Keep state flat — no nested dicts. Each node reads/writes specific keys.
- Use `Annotated` with reducer functions only when appending (e.g. list of chapters)

## Nodes
- Signature: `def node_name(state: BriefcastState) -> dict`
- Return only the keys being updated, not the full state
- Nodes must not call external APIs directly — delegate to `briefcast/tools/`
- One file per node in `briefcast/nodes/`

## Graph wiring (in graph.py)
- Use `StateGraph(BriefcastState)` → `add_node` → `add_edge` → `compile()`
- Use conditional edges only at real decision points (e.g. skip translation when input lang = output lang)
- Import `START` and `END` from `langgraph.graph`
