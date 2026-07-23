# ReqGraph Milestone E Implementation Report

## Delivery status

Milestone E is implemented as a delta over the completed Milestone D repository. The release overlay contains only added or modified files in their original repository-relative paths.

Version identifiers:

```text
reqgraph:           1.0.0
reqgraph-scenarios: 1.0.0
semantic milestone: milestone-e.v1
```

Milestone E closes the originally planned implementation sequence by converting the semantic engine, solver laboratory, and scenario calculus into an OSS-quality release with operational contracts, performance tooling, deployment defaults, compatibility gates, and a visual release workbench.

## Implemented scope

### 1. Structured execution telemetry

- dependency-free `TraceRecorder`, `TraceBundle`, `TraceEvent`, and per-stage metrics;
- measured compilation, policy, exception, eligibility, allocation, solving, contribution, explanation, and certificate stages;
- explicit `ok`, `error`, and `cancelled` trace states;
- cooperative `CancellationToken` checkpoints in the audit pipeline;
- idempotent trace finalization and post-finalization immutability;
- optional trace attachment to `AuditResult` without changing deterministic certificate semantics.

### 2. Reproducible benchmark system

- benchmark cases, samples, environment records, distributions, reports, and comparisons;
- warmup and measured iterations;
- minimum, median, mean, p95, maximum, and standard deviation;
- total and per-stage latency;
- correctness-preserving scenario materialization;
- authoritative-backend selection from scenario contracts;
- configurable relative regression thresholds;
- smoke and solver-core benchmark suites;
- CLI, Django API, tooling scripts, and Studio visualization.

### 3. Durable bounded execution

- framework-independent `SQLiteExecutionStore`;
- bounded `LocalExecutionManager` worker pool;
- idempotency-key deduplication;
- queued, running, succeeded, failed, and cancelled states;
- progress and status messages;
- cooperative cancellation for queued or running jobs;
- durable result, trace, error, and log artifacts;
- request and artifact-size bounds;
- startup recovery of interrupted jobs using `RUNTIME_RESTARTED`;
- explicit SQLite commit, rollback, and connection-close ownership;
- audit, scenario, and benchmark operation handlers in the Django shell.

The local runtime deliberately does not claim distributed exactly-once execution or arbitrary instruction-level resume. Its versioned operation and artifact contracts are intended to support future worker implementations.

### 4. Public compatibility gates

- deterministic `CompatibilityManifest` over every public schema;
- retained Milestone D `0.4.0` registry baseline;
- recursive compatibility inspection of properties, `$defs`, legacy `definitions`, array items, references, constants, enums, required fields, numeric and collection bounds, patterns, formats, additional properties, and combinator alternatives;
- additive versus breaking impact classification;
- machine-readable compatibility reports and CI release gate.

Final compatibility result:

```text
baseline:          0.4.0
candidate:         1.0.0
public schemas:    50
breaking changes:  0
additive changes:  19
compatible:         yes
```

The 19 additive observations include newly public operational schemas and nested definitions introduced by the optional audit trace contract. No prior public schema or accepted contract was removed according to the declared comparator.

### 5. Hardened server and deployment path

- environment-driven Django secret, debug, hosts, CORS, database, request, worker, and artifact settings;
- request IDs and response propagation;
- request-body limits;
- explicit CORS origins rather than permissive wildcard behavior;
- security response headers and secure-cookie controls;
- production Gunicorn server image running as a non-root user;
- built Studio served through Nginx;
- `/api/` reverse proxying;
- persistent operation database volume;
- health checks and a single-process local-runtime topology.

### 6. Studio Release Lab

The Studio now contains Audit, Scenario, and Release workspaces. Release Lab supports:

- running scenario benchmark suites;
- viewing total and per-stage distributions;
- submitting durable benchmark jobs;
- polling job progress;
- cancelling jobs;
- browsing result, trace, and error artifacts;
- viewing the public-schema compatibility manifest and fingerprints.

### 7. OSS packaging and governance

- versioned `1.0.0` metadata for both Python distributions;
- `py.typed` markers in both wheels;
- console scripts for `reqgraph` and `reqgraph-scenarios`;
- Python 3.12/3.13 CI matrix;
- package build, metadata, schema, corpus, compatibility, benchmark, Studio, and milestone gates;
- Apache-2.0 licensing;
- contribution, security, conduct, citation, changelog, migration, deployment, extension, benchmarking, public API, operations, and release documentation;
- six Milestone E architecture decisions (`ADR-019` through `ADR-024`).

## New application endpoints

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

## New public schemas

Milestone E expands the combined registry from 41 to 50 public schemas by adding:

```text
trace-bundle.v1
benchmark-report.v1
benchmark-comparison.v1
compatibility-manifest.v1
schema-compatibility-report.v1
execution-request.v1
execution-job.v1
execution-artifact.v1
scenario-benchmark-suite.v1
```

`audit-result.v1` additionally receives an optional `trace_bundle` property.

## Validation results

```text
Tests collected:                      80
Tests passed:                         76
Dependency-gated skips:                4
Aggregate statement coverage:         81%
Resource-warning-as-error run:        passed
Milestone A validator:                passed
Milestone B validator:                passed
Milestone C validator:                passed
Milestone D validator:                passed
Milestone E validator:                passed
Matching/exhaustive comparisons:      1,346 passed
Built-in corpus executions:           12/12 passed
Public JSON Schemas:                  50
Schema compatibility:                 0 breaking / 19 additive
Python byte-compilation:              passed
Benchmark smoke suite:                passed
Benchmark self-comparison:            0 regressions
TypeScript/TSX transpilation:         15/15 passed
Strict framework-free TS contracts:   passed
Core wheel construction:              passed
Scenario wheel construction:          passed
Installed-wheel module CLI smoke:     passed
Wheel entry-point metadata:           passed
```

Dependency-gated skips:

- one Django API runtime module because Django is not installed in the local execution environment;
- three CP-SAT parity tests because OR-Tools is not installed locally.

Locally unavailable release tools:

- Ruff;
- mypy;
- twine;
- the `build` frontend used for source distributions;
- frontend dependencies required for the complete Vite production build.

Those tools are declared and exercised by CI. Locally, Python compilation, tests, wheel builds via `pip wheel --no-build-isolation`, wheel installation/import, console metadata, TypeScript transpilation, and strict framework-independent TypeScript contracts were executed successfully. These limitations are not reported as successful local checks.

## Built wheel artifacts

```text
reqgraph-1.0.0-py3-none-any.whl
SHA-256 075d79c5b933a75f37c701b3fa996f3de1ae9c4c61bc8ae3efdfd9fb548697ab

reqgraph_scenarios-1.0.0-py3-none-any.whl
SHA-256 9533bbea15edfb03d977789f7c592a5b4cec1e8dd55e2aa999b15472864deb8e
```

Both wheels contain their respective `py.typed` marker. Installed-wheel module smoke tests returned a satisfied minimal audit and four non-isomorphic representatives for the bounded 2×2 universe. Distribution metadata exposes the expected console entry points.

## Benchmark smoke observations

The final local smoke report used authoritative exhaustive solving and completed all four cases:

```text
REQ-001  median 3.238 ms
ALC-002  median 4.007 ms
AGG-001  median 1.633 ms
UNK-001  median 2.054 ms
```

These measurements characterize this container only and are not treated as portable performance guarantees. The checked suite and report format, rather than these absolute values, form the durable release artifact.

## Explicit non-goals

ReqGraph 1.0 does not implement:

- distributed execution or cross-host cancellation;
- multi-tenant authorization;
- production SIS connectors;
- future-term schedule planning;
- OCR or natural-language catalog ingestion;
- arbitrary executable custom predicates;
- exactly-once effects across external systems.

The stable semantic, certificate, scenario, trace, benchmark, execution, artifact, and compatibility contracts are intended to support those future systems without weakening the current core boundary.
