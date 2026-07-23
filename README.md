# ReqGraph — Milestone D

ReqGraph is a framework-independent semantic engine for compiling, allocating, validating, explaining, replaying, and systematically testing versioned academic requirement audits.

Milestone D adds a complete **scenario calculus** around the Milestone C audit engine:

- generic `ScenarioSpec` and domain-neutral `SemanticKernel` contracts;
- a stable twelve-family semantic registry and executable seed corpus;
- academic materialization through the normal ReqGraph public models;
- explicit expectation, exhaustive, differential, and metamorphic oracles;
- reproducible constrained generators and semantics-aware transformations;
- bounded exhaustive enumeration with bipartite-isomorphism reduction;
- failure shrinking into minimal regression kernels;
- semantic execution diffing;
- automatically derived coverage signatures, ledgers, and gap plans;
- Django APIs and a visual Studio Scenario Lab.

The scenario machinery is a separately installable package. `reqgraph-core` remains independent of Django, React, PostgreSQL, institution-specific degree models, and adversarial-generation dependencies.

## Repository products

```text
packages/reqgraph-core/       deterministic audit and allocation engine
packages/reqgraph-scenarios/  scenario language, oracles, generation, shrinking, coverage
apps/server/                  Django API shell
apps/studio/                  React/TypeScript semantic workbench and Scenario Lab
```

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e '.[dev,server,solver]'
python -m pip install --no-deps -e packages/reqgraph-scenarios
pytest
python tooling/validate_milestone_d.py
```

The `solver` extra installs OR-Tools. Without it, direct evaluation, bounded exhaustive solving, and matching remain available while CP-SAT reports an explicit unsupported capability.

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

## Scenario CLI

Execute an adversarial corpus scenario:

```bash
reqgraph-scenarios run examples/scenarios/corpus/ALC-002.yaml
```

Generate a reproducible semantic motif:

```bash
reqgraph-scenarios generate \
  --motif alternating_path \
  --requirements 2 \
  --evidence 2 \
  --seed 23
```

Enumerate a bounded eligibility-graph universe:

```bash
reqgraph-scenarios enumerate --requirements 2 --evidence 2
```

Execute the corpus and calculate semantic coverage:

```bash
reqgraph-scenarios corpus \
  --path examples/scenarios/corpus \
  --execute
```

Shrink and compare scenarios:

```bash
reqgraph-scenarios shrink failing.yaml --failure-kind differential
reqgraph-scenarios diff left.yaml right.yaml
```

The original engine CLI remains available:

```bash
reqgraph compile examples/minimal/program.yaml
reqgraph evaluate examples/minimal/program.yaml examples/minimal/evidence.yaml
reqgraph solve examples/adversarial/alternating-path-program.yaml examples/adversarial/alternating-path-evidence.yaml --backend auto
reqgraph audit examples/realistic/multiscope-program.yaml examples/realistic/multiscope-evidence.yaml --backend exhaustive
```

## Scenario execution model

```text
ScenarioSpec
    ↓
explicit world or domain-neutral SemanticKernel
    ↓
academic materialization
    ↓
normal ReqGraph compiler, policy, exception, eligibility, and solver path
    ↓
execution profiles
    ↓
expectation / exhaustive / differential / metamorphic oracle
    ↓
ScenarioExecution + CoverageSignature + semantic fingerprint
```

Testing representations do not bypass production semantics. A kernel is materialized into the same versioned requirement, evidence, policy, exception, and temporal artifacts consumed by ordinary audits.

## Semantic families

```text
REQ  requirement composition       ELG  eligibility
ALC  allocation                    CON  consumption
AGG  aggregates                    EVD  evidence normalization
POL  policy                        EXC  exceptions
VER  temporal/versioning           UNK  uncertainty
OBJ  optimization                  EXP  explanation
```

The built-in corpus includes one executable seed for every family. Coverage signatures are derived automatically and can span several families, graph motifs, primitives, interactions, statuses, and solver capabilities.

## Expected versus erroneous divergence

Differential disagreement is not automatically classified as failure. A scenario declares:

- required divergence codes;
- forbidden divergence codes;
- whether compatible backends must agree;
- which backend is authoritative.

The canonical alternating-path scenario intentionally requires greedy status and objective divergence while exhaustive and matching produce independently validated authoritative results.

## Bounded-universe verification

For configured small bounds, ReqGraph enumerates every labeled bipartite eligibility graph, rejects graphs outside the declared universe, deduplicates isomorphic representatives, classifies motifs, and solves each representative authoritatively.

The default 2×2 universe contains:

```text
16 labeled graphs
 9 accepted labeled graphs
 4 non-isomorphic representatives
 3 feasible representatives
 1 infeasible representative
```

Beyond exhaustive bounds, seeded generators and metamorphic transformations provide reproducible exploration.

## API additions

```text
GET  /api/scenarios/families
GET  /api/scenarios/corpus
POST /api/scenarios/materialize
POST /api/scenarios/run
POST /api/scenarios/generate
POST /api/scenarios/transform
POST /api/scenarios/shrink
POST /api/scenarios/diff
POST /api/coverage/ledger
POST /api/coverage/plan
POST /api/universe/enumerate
```

## Studio Scenario Lab

The Studio includes:

- editable YAML `ScenarioSpec` source;
- built-in corpus browsing;
- semantic-kernel requirement/evidence graph;
- authoritative assignment overlays;
- backend support, outcome, objective, and divergence views;
- expectation and oracle findings;
- motif generation;
- structured transformations;
- failure shrinking;
- bounded-universe exploration;
- coverage ledger and uncovered-region planning.

The original audit workbench remains available for programs, evidence, policies, exceptions, allocation, contributions, explanations, certificates, and replay.

## Public schemas

`tooling/export_schemas.py` exports both core and scenario contracts. Scenario schemas include:

```text
scenario.v1
semantic-kernel.v1
materialized-scenario.v1
scenario-execution.v1
scenario-semantic-diff.v1
scenario-generator.v1
scenario-shrink-result.v1
bounded-universe.v1
bounded-universe-result.v1
coverage-signature.v1
coverage-ledger.v1
coverage-plan.v1
transformation-request.v1
shrink-request.v1
```

## Documentation

- `docs/MILESTONE_A.md` — visual semantic evaluator foundation
- `docs/MILESTONE_B.md` — allocation and solver architecture
- `docs/MILESTONE_C.md` — policies, exceptions, explanations, and certificates
- `docs/MILESTONE_D.md` — scenario calculus, bounded universes, and coverage
- `docs/adr/` — architecture decision records
