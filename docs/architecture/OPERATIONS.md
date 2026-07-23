# Operations architecture

## Lifecycle

```text
ExecutionRequest
    ↓ idempotent create
ExecutionJob: queued
    ↓ bounded worker
ExecutionJob: running
    ↓ handler + CancellationToken + TraceRecorder
Result / Trace / Error artifacts
    ↓ terminal update
succeeded | failed | cancelled
```

## Durability

`SQLiteExecutionStore` uses WAL mode, foreign keys, indexed job status, and one connection per store operation. On startup, jobs left in `queued` or `running` are marked failed with `RUNTIME_RESTARTED`; the local runtime does not falsely imply that interrupted Python execution can resume from an arbitrary instruction.

## Cancellation

Cancellation is cooperative. A request sets `cancel_requested`, signals the in-memory token when available, and the semantic pipeline checks the token at stage boundaries. A job cancelled before a worker starts is terminal immediately. A backend that cannot be interrupted internally may finish its current backend call before the next cancellation boundary.

## Artifacts

Artifacts are immutable JSON payloads classified as result, trace, error, or log. Each has a stable identity, byte size, content type, timestamp, and semantic fingerprint. Size limits are enforced before persistence.

## Future adapters

A distributed adapter should preserve the public models while replacing:

- `SQLiteExecutionStore` with a transactional shared store;
- `ThreadPoolExecutor` with Celery, a queue service, or Kubernetes Jobs;
- process-local cancellation tokens with a shared cancellation signal;
- local JSON artifacts with object storage.
