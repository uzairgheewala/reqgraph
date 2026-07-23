# Public Python API

The stable 1.0 API is exported from `reqgraph`.

```python
from reqgraph import (
    CancellationToken,
    LocalExecutionManager,
    ObjectiveProfile,
    SQLiteExecutionStore,
    SolveLimits,
    SolverBackendName,
    TraceRecorder,
    compile_program,
    run_audit,
    solve_program,
)
```

Canonical models remain available from their defining modules. Public artifacts carry explicit `schema_version` fields and can be exported through `reqgraph.schemas.schema_registry()`.

## Stability rules

- Published `*.v1` schemas are compatibility checked.
- Optional fields may be added without changing the schema name.
- Removing a field, adding a required field, narrowing an enum, or changing a field's JSON type requires a new schema version.
- Solver backends may expand their capability regions but may not silently approximate unsupported semantics.
- Human-readable explanation text may improve; explanation fact codes and structured references are the durable contract.
