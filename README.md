# ReqGraph 1.0

ReqGraph is a typed, explainable, versioned requirements engine for evaluating academic programs, allocating contested evidence, validating solver results, reproducing historical audits, and systematically exploring the semantic scenario universe.

The project was designed around a harder problem than “does this transcript contain these courses?” It handles nested requirements, contested course allocation, multidimensional counting, policy precedence, student-specific exceptions, historical versions, uncertainty, multiple solver backends, native explanations, and durable audit certificates.

## Repository products

```text
packages/reqgraph-core/       semantic compiler, audit engine, solvers, telemetry, runtime
packages/reqgraph-scenarios/  kernels, corpus, generators, oracles, shrinking, coverage, benchmarks
apps/server/                  Django API and durable local operation service
apps/studio/                  React/TypeScript Audit, Scenario, Solver, and Release Labs
```

## 1.0 capabilities

### Semantic engine

- typed discriminated-union requirement IR;
- structural and semantic compiler diagnostics;
- canonical normalization and stable fingerprints;
- evidence normalization and repeat policies;
- eligible, ineligible, and unknown candidate relations;
- direct, greedy, exhaustive, matching, and optional CP-SAT execution;
- independent post-solve validation;
- multidimensional consumption and overlap limits;
- credit, GPA, residency, and distinctness aggregates;
- waivers, substitutions, exclusions, threshold overrides, sharing permissions, forced assignments, and catalog overrides;
- immutable versions and historical replay;
- structured explanation facts and audience projections;
- reproducible audit certificates.

### Scenario calculus

- generic `ScenarioSpec` and domain-neutral `SemanticKernel`;
- twelve semantic families;
- explicit, exhaustive, differential, and metamorphic oracles;
- constrained motif generation;
- semantics-aware transformations;
- bounded non-isomorphic universe enumeration;
- failure shrinking;
- semantic diffing;
- coverage ledgers and gap planning.

### Production engineering

- per-stage `TraceBundle` telemetry for every audit;
- cooperative cancellation boundaries;
- scenario-based benchmark suites and regression comparison;
- SQLite-backed durable jobs, idempotency, progress, restart recovery, and immutable artifacts;
- public-schema compatibility manifests;
- environment-driven Django hardening;
- production Gunicorn and Nginx containers;
- CI packaging, typing, compatibility, benchmark, and release gates;
- a visual Release Lab.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e '.[dev,server,solver]'
python -m pip install --no-deps -e packages/reqgraph-scenarios
pytest
python tooling/validate_milestone_e.py
```

The `solver` extra installs OR-Tools. Without it, direct evaluation, exhaustive solving, and matching remain available while CP-SAT reports explicit unsupported capability.

## Python API

```python
import yaml

from reqgraph import run_audit
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.requirements import RequirementProgramVersion

program = RequirementProgramVersion.model_validate(
    yaml.safe_load(open("examples/minimal/program.yaml"))
)
evidence = EvidenceSnapshot.model_validate(
    yaml.safe_load(open("examples/minimal/evidence.yaml"))
)

result = run_audit(program, evidence, backend="exhaustive")
print(result.status)
print(result.certificate.certificate_id)
print(result.trace_bundle.duration_ms)
```

## Command line

```bash
reqgraph compile examples/minimal/program.yaml
reqgraph audit examples/minimal/program.yaml examples/minimal/evidence.yaml --backend exhaustive
reqgraph benchmark examples/minimal/program.yaml examples/minimal/evidence.yaml --iterations 5
reqgraph compatibility-manifest --output compatibility.json

reqgraph-scenarios run examples/scenarios/corpus/ALC-002.yaml
reqgraph-scenarios generate --motif alternating_path --requirements 2 --evidence 2 --seed 23
reqgraph-scenarios enumerate --requirements 2 --evidence 2
reqgraph-scenarios benchmark --scenario ALC-002 --iterations 5
```

## Server and Studio

Development:

```bash
cd apps/server
python manage.py runserver 0.0.0.0:8000

cd apps/studio
npm install
npm run dev
```

Container deployment:

```bash
docker compose up --build
```

Open the Studio at `http://localhost:8080`. The development Vite server remains available at `http://localhost:5173` when run directly.

The Studio contains:

- **Audit Workbench** — source, evidence, policies, exceptions, solvers, allocations, contributions, explanations, and certificates;
- **Scenario Lab** — corpus, generators, transformations, shrinking, bounded universes, differential oracles, and coverage;
- **Release Lab** — benchmark stage latency, durable jobs, cancellation, artifacts, traces, and compatibility fingerprints.

## Durable operations API

```bash
curl -X POST http://localhost:8000/api/operations/submit \
  -H 'Content-Type: application/json' \
  -d '{
    "kind": "benchmark",
    "idempotency_key": "demo-smoke-1",
    "payload": {
      "spec": {
        "suite_name": "demo",
        "scenario_ids": ["REQ-001", "ALC-002"],
        "warmups": 0,
        "iterations": 3
      }
    }
  }'
```

Retrieve `/api/operations/{job_id}` and `/api/operations/{job_id}/artifacts` to inspect status, result, trace, or error artifacts.

## Benchmarks

```bash
python tooling/run_benchmarks.py benchmarks/suites/smoke.yaml --output candidate.json
python tooling/compare_benchmarks.py baseline.json candidate.json --threshold-percent 20
```

Reports separate compilation, policy resolution, exception application, eligibility, allocation construction, solving, contributions, explanations, and certificate construction.

## Compatibility

Milestone D's schema registry is retained at `compatibility/baselines/0.4.0.json`.

```bash
python tooling/export_schemas.py
python tooling/check_schema_compatibility.py
```

The compatibility gate reports removed schemas or properties, newly required properties, changed types, narrowed enums, stricter bounds, and other contract changes.

## Validation

```bash
python tooling/export_schemas.py
python tooling/export_scenario_corpus.py
pytest --cov=reqgraph --cov=reqgraph_scenarios --cov-report=term-missing
python tooling/check_schema_compatibility.py
python tooling/validate_milestone_b.py
python tooling/validate_milestone_c.py
python tooling/validate_milestone_d.py
python tooling/validate_milestone_e.py
cd apps/studio && npm run build
python -m build
cd packages/reqgraph-scenarios && python -m build
```

## Documentation

- [Milestone E architecture](docs/MILESTONE_E.md)
- [Public API](docs/PUBLIC_API.md)
- [Extension guide](docs/EXTENDING_REQGRAPH.md)
- [Benchmark methodology](docs/BENCHMARKING.md)
- [Operations architecture](docs/architecture/OPERATIONS.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Migration to 1.0](docs/MIGRATION_1_0.md)
- [Release checklist](docs/RELEASE_CHECKLIST.md)
- [Security policy](SECURITY.md)
- [Contributing](CONTRIBUTING.md)

## Scope boundary

ReqGraph 1.0 evaluates current evidence against versioned requirements. It does not yet implement future-term course scheduling, SIS ingestion, OCR, advisor workflow software, tenant authorization, or distributed exactly-once execution. Those systems can consume the stable semantic, scenario, operation, artifact, and certificate contracts without changing the core engine.

## License

Apache-2.0.
