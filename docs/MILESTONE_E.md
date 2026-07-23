# Milestone E — OSS-quality release, operations, and performance engineering

Milestone E closes the original ReqGraph plan by turning the semantic engine, solver laboratory, and scenario calculus into a release-ready open-source system. It adds structured telemetry, reproducible benchmarks, durable local execution, cooperative cancellation, compatibility gates, hardened deployment defaults, package release checks, and a Release Lab in Studio.

## Product boundary

ReqGraph 1.0 consists of four interoperable products:

```text
reqgraph-core          deterministic semantic engine and operational contracts
reqgraph-scenarios     scenario calculus, generation, oracles, coverage, benchmarks
reqgraph-server        HTTP APIs and bounded durable execution service
reqgraph-studio        audit, scenario, solver, and release workbenches
```

The dependency direction remains:

```text
reqgraph-scenarios ──▶ reqgraph-core
reqgraph-server    ──▶ reqgraph-core + reqgraph-scenarios
reqgraph-studio    ──▶ versioned HTTP/JSON contracts
```

`reqgraph-core` still has no Django, database, React, or scenario-package dependency.

## Structured telemetry

Every `run_audit` call now emits a versioned `TraceBundle` containing ordered events and measured spans for:

- base compilation;
- policy resolution;
- exception application;
- effective-program compilation;
- eligibility construction;
- allocation-problem construction;
- solving;
- contribution accounting;
- explanation construction;
- certificate construction.

Tracing is dependency-free and local by default. `TraceRecorder` can be supplied by a caller, and `CancellationToken` is checked at safe pipeline boundaries. Cancellation is explicit and never reported as infeasibility.

## Benchmark system

`BenchmarkReport` separates total audit latency from each pipeline stage. Reports retain:

- environment and ReqGraph version;
- warmup and measured iteration counts;
- minimum, median, mean, p95, maximum, and standard deviation;
- backend selection and audit status per sample;
- the final complete trace bundle;
- semantic fingerprints.

`BenchmarkComparison` performs release-to-release relative comparison. Correctness remains outside the performance score: a faster invalid solution is never considered an improvement.

Scenario benchmarks materialize normal ReqGraph worlds from the corpus and select each scenario's authoritative backend where available.

## Durable execution runtime

The framework-independent runtime contains:

- `SQLiteExecutionStore`;
- `LocalExecutionManager`;
- a bounded worker pool;
- idempotency-key deduplication;
- queued, running, succeeded, failed, and cancelled states;
- durable result, trace, error, and log artifacts;
- cooperative cancellation;
- startup recovery for interrupted jobs;
- payload and artifact size limits.

The local runtime is deliberately not presented as a distributed queue. Its contracts are designed so a future Celery, Kubernetes Job, or hosted worker implementation can preserve the same request, job, artifact, and trace schemas.

## Compatibility gates

Every public JSON Schema is fingerprinted in `CompatibilityManifest`. The compatibility comparator detects:

- removed public schemas;
- removed properties;
- newly required properties;
- JSON type changes;
- enum-value removals and additions;
- stricter or relaxed bounds;
- nested `$defs` and legacy `definitions`;
- array item contracts and `$ref`/`const` changes;
- string pattern and format changes;
- changes to additional-property behavior;
- added or removed combinator alternatives.

Milestone D's 0.4.0 schema registry is retained as a checked baseline. ReqGraph 1.0 adds contracts without introducing a detected breaking change to the declared public schemas.

## Server hardening

The Django shell now provides:

```text
POST /api/benchmarks/run
POST /api/benchmarks/compare
GET  /api/compatibility/manifest
POST /api/compatibility/report
GET  /api/operations
POST /api/operations/submit
GET  /api/operations/{job_id}
POST /api/operations/{job_id}/cancel
GET  /api/operations/{job_id}/artifacts
GET  /api/artifacts/{artifact_id}
```

Runtime settings are environment-driven. Request IDs, request-size limits, explicit CORS origins, secure response headers, bounded workers, artifact limits, and SQLite paths are configurable without changing source.

## Release Lab

Studio now includes a Release Lab alongside the Audit Workbench and Scenario Lab. It supports:

- running the scenario smoke benchmark;
- viewing total and stage medians;
- queuing a durable benchmark operation;
- inspecting persisted job status and progress;
- cancelling queued or running work;
- viewing result, error, and trace artifacts;
- browsing the complete public-schema fingerprint manifest.

## Packaging and deployment

ReqGraph and ReqGraph Scenarios are versioned at `1.0.0`. Both distributions include typed public APIs and independent build metadata. CI now checks:

- Python 3.12 and 3.13;
- linting and strict typing;
- unit, conformance, API, and scenario tests;
- schema and corpus regeneration;
- compatibility against 0.4.0;
- Milestone B–E validators;
- benchmark smoke execution;
- Studio type checking and production build;
- Python wheel and source distribution construction;
- `twine check` metadata validation.

The production Docker path uses Gunicorn for Django and a built Studio served by Nginx. The Nginx layer proxies `/api/` to the server and applies basic security headers.

## Acceptance commands

```bash
python -m pip install -e '.[dev,server,solver]'
python -m pip install --no-deps -e packages/reqgraph-scenarios
python tooling/export_schemas.py
python tooling/export_scenario_corpus.py
pytest
python tooling/check_schema_compatibility.py
python tooling/validate_milestone_b.py
python tooling/validate_milestone_c.py
python tooling/validate_milestone_d.py
python tooling/validate_milestone_e.py
python tooling/run_benchmarks.py benchmarks/suites/smoke.yaml
cd apps/studio && npm run build
python -m build
cd packages/reqgraph-scenarios && python -m build
```

## Explicit non-goals

The 1.0 local runtime does not claim distributed exactly-once execution, cross-host cancellation, tenant authorization, or production SIS ingestion. Future implementations can replace the local worker/store while retaining the public operation and artifact contracts.
