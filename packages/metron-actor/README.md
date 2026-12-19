# metron-actor

Application-side conductor of the Metron acting loop ([ADR 0018](../../docs/adr/0018-actor-refinement-loop.md)).
No dependencies. It runs the commands the knowledge service orders and hands questions back to the caller.

```python
from metron_actor import Conductor

conductor = Conductor(decide, execute)   # decide: the knowledge service; execute: your tools
order = conductor.start("some_task")     # runs until ask, done, failed or error
if order["kind"] == "ask":
    order = conductor.answer(value)
```

`decide(state, event)` returns `{"state", "order"}`. `execute(command, args)` returns `{"ok", "facts"}`.
In production `decide` calls `csk_advance`; camera-calibrations does it in `mcp/acting.py`.
