# ReqGraph — Milestone C

ReqGraph is a framework-independent semantic engine for compiling, allocating, validating, explaining, and replaying versioned academic requirement audits.

Milestone C extends the Milestone B allocation engine into a realistic audit system with:

- explicit institution/program policy resolution;
- multidimensional evidence consumption;
- credit, GPA, and distinct-value aggregates;
- cross-scope overlap rules and sharing permissions;
- versioned waivers, substitutions, exclusions, threshold overrides, evidence reclassification, forced assignments, and catalog overrides;
- effective-date-aware programs, policies, course versions, and exception sets;
- structured explanation graphs and audience-specific projections;
- independently validated, deterministic audit certificates;
- historical replay and semantic certificate comparison;
- a Studio workbench for policies, exceptions, contributions, explanations, certificates, and replay.

The core package remains independent of Django, React, PostgreSQL, and any institution-specific degree model.

## Quick start

### Python and server

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e '.[dev,server,solver]'
pytest
python tooling/validate_milestone_c.py
```

The `solver` extra installs OR-Tools. Without it, matching and bounded exhaustive solving remain operational while CP-SAT reports an explicit unsupported capability.

### Django API

```bash
cd apps/server
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

### Studio

```bash
cd apps/studio
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` to Django on port 8000.

## Milestone C CLI

Run a complete audit and optionally export its certificate:

```bash
reqgraph audit \
  examples/realistic/multiscope-program.yaml \
  examples/realistic/multiscope-evidence.yaml \
  --policies examples/realistic/multiscope-policies.yaml \
  --exceptions examples/realistic/multiscope-exceptions.yaml \
  --as-of 2026-07-01 \
  --backend exhaustive \
  --certificate-output audit-certificate.json
```

Replay the certificate against explicit inputs:

```bash
reqgraph replay \
  audit-certificate.json \
  examples/realistic/multiscope-program.yaml \
  examples/realistic/multiscope-evidence.yaml \
  --policies examples/realistic/multiscope-policies.yaml \
  --exceptions examples/realistic/multiscope-exceptions.yaml \
  --backend exhaustive
```

Earlier commands remain available:

```bash
reqgraph compile examples/minimal/program.yaml
reqgraph evaluate examples/minimal/program.yaml examples/minimal/evidence.yaml
reqgraph solve examples/adversarial/alternating-path-program.yaml examples/adversarial/alternating-path-evidence.yaml --backend auto
reqgraph compare examples/adversarial/alternating-path-program.yaml examples/adversarial/alternating-path-evidence.yaml
reqgraph compare-certificates left.json right.json
```

## Audit execution model

```text
Versioned program + evidence snapshot
        +
Policy stack + exception-set version + temporal context
        ↓
Base compilation
        ↓
Policy resolution and non-destructive exception overlays
        ↓
Effective compilation
        ↓
Evidence normalization and three-valued eligibility
        ↓
Scope/dimension-aware allocation problem
        ↓
Authoritative solver + independent validation
        ↓
Contribution ledger + explanation graph
        ↓
Deterministic audit certificate
```

## Multidimensional consumption

Evidence is not represented by one global `used` flag. A course can simultaneously:

- occupy one exclusive major slot;
- occupy a separate minor slot when overlap policy permits;
- contribute units to total-credit and upper-division aggregates;
- contribute to GPA;
- contribute a subject, residency, or origin value to distinctness requirements.

Exclusive capacity is enforced by `(evidence, scope, consumption_dimension)`. Cross-scope sharing is governed separately by explicit overlap rules and targeted sharing exceptions.

## Policies and exception overlays

Published requirement programs remain immutable. Effective semantics are assembled from:

```text
base program
+ resolved policy stack
+ versioned student exception set
```

Exceptions never destructively rewrite the base artifact. `ExceptionOverlayArtifact` retains both base and effective programs/evidence, applied/ignored/invalid exception facts, and diagnostics.

Supported exception operations include:

- waiver;
- substitution;
- exclusion;
- threshold override;
- evidence reclassification;
- sharing permission;
- forced assignment;
- catalog/program-version override.

Conflicting field overrides use explicit priority followed by stable exception identity and emit `EXC-W002`.

## Explanation and certificate authority

Human-readable prose is never authoritative. Every audit emits structured decision facts covering:

- outcomes and remaining amounts;
- eligibility predicates;
- selected and unselected assignments;
- policy sources;
- exceptions;
- uncertainty;
- overlap observations;
- solver objective selection.

Student, advisor, administrator, and developer explanations are projections of one immutable explanation graph.

An `AuditCertificate` binds:

- program, evidence, policy, exception, temporal-context, and objective fingerprints;
- governing program/catalog versions;
- solver backend and solve status;
- canonical assignments;
- complete requirement outcomes;
- contribution-ledger and explanation-graph fingerprints;
- independent validation status.

## API additions

```text
POST /api/policies/resolve
POST /api/exceptions/apply
POST /api/audits/run
POST /api/audits/replay
POST /api/certificates/compare
POST /api/explanations/project
```

Existing compile, eligibility, evaluate, allocation, solve, and comparison endpoints now accept policy stacks, exception sets, and temporal context.

## Documentation

- `docs/MILESTONE_A.md` — visual semantic evaluator foundation
- `docs/MILESTONE_B.md` — allocation and solver architecture
- `docs/MILESTONE_C.md` — realistic audit semantics, explanations, and certificates
- `docs/adr/` — architecture decision records
