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

Workers on one host share a SQLite WAL file. Each write takes a `BEGIN IMMEDIATE` transaction with a 30-second busy timeout. Submission binds a key to the operation kind and SHA-256 of the canonical JSON payload. Metadata does not change identity. A replay returns the original job. Conflicting submissions receive HTTP 409.

Opening a store preserves queued and leased work. Each claim increments the job's epoch and attempt count. The worker renews at one third of the lease lifetime. An expired job can restart from its original inputs until its attempt budget is spent. A permanent handler failure terminates immediately. Cancellation, progress, retries and publication check current ownership or act through the cancellation request. The result, its SHA-256, the trace, the single ledger entry and the terminal update commit together. Handlers can execute more than once and must make any external effects idempotent.

The server reads `REQGRAPH_RUNTIME_DB`, `REQGRAPH_LEASE_TTL_MS` (default 30000) and `REQGRAPH_MAX_ATTEMPTS` (default 3, persisted at submission). With both packages installed, run `python -m api.worker --db PATH --worker-id NAME --lease-ttl-ms 30000` from `apps/server` to consume the same queue. Use an absolute local path and a common monotonic clock. Add `--once` to try a single claim. Stop legacy writers before upgrading. Interrupted legacy jobs with partial artifacts are held for review as `LEGACY_PARTIAL_COMMIT`.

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
