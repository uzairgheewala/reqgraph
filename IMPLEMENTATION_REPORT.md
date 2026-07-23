# ReqGraph Milestone D Implementation Report

## Delivery status

Milestone D is implemented as a delta over the completed Milestone C repository. The release archive contains only added or modified files in their original repository-relative directory structure.

Version identifiers:

```text
reqgraph:           0.4.0
reqgraph-scenarios: 0.4.0
semantic milestone: milestone-d.v1
```

## Implemented scope

### 1. Generic scenario contracts

- `ScenarioSpec`, `ScenarioIntent`, `ConstructionSpec`, `ExecutionProfile`, `OracleSpec`, and `ExpectationContract`;
- domain-neutral `SemanticKernel` with demand, evidence, eligibility, root composition, scope, resource dimension, and overlap semantics;
- explicit construction modes for kernel, generated, derived, and fully explicit worlds;
- deterministic fingerprints and public JSON Schemas.

### 2. Materialization and corpus

- academic materialization using normal ReqGraph requirement/evidence/policy contracts;
- stable twelve-family registry (`REQ`, `ELG`, `ALC`, `CON`, `AGG`, `EVD`, `POL`, `EXC`, `VER`, `UNK`, `OBJ`, `EXP`);
- twelve executable built-in seed scenarios;
- YAML corpus export and reload;
- family, behavior, bug-class, semantic-claim, and tag metadata.

### 3. Oracle and differential execution

- expectation, exhaustive, differential, and metamorphic oracle contracts;
- authoritative-backend selection;
- required and forbidden outcome, assignment, diagnostic, explanation, and divergence assertions;
- backend status, objective, and canonical-assignment divergence detection;
- explicit distinction between expected baseline divergence and correctness regression;
- inherited independent solution validation.

### 4. Generation, transformation, and shrinking

- seeded constrained bipartite generator;
- alternating-path, Hall-deficiency, symmetric, disconnected, fork, and join motifs;
- reorder, rename, irrelevant-evidence, eligible-evidence, evidence-removal, edge-removal, equivalent-clone, and disconnected-scale transformations;
- declared equivalent, non-decreasing, non-increasing, and may-change metamorphic relations;
- iterative failure-preserving reduction of requirements, evidence, and eligibility edges.

### 5. Bounded universes and semantic coverage

- exhaustive labeled graph enumeration under explicit bounds;
- graph validity filters and `max_labeled_graphs` guard;
- bipartite-isomorphism canonicalization;
- authoritative feasibility and motif classification;
- automatically derived `CoverageSignature`;
- aggregate `CoverageLedger` for families, primitives, motifs, interactions, and statuses;
- actionable `CoveragePlan` with generator suggestions;
- semantic execution diff with first-divergence reporting.

### 6. Application surfaces

- Django scenario, coverage, and universe endpoints;
- merged core/scenario schema registry;
- `reqgraph-scenarios` CLI;
- React/TypeScript Scenario Lab for corpus browsing, graph visualization, generation, transformation, shrinking, bounded enumeration, oracle inspection, semantic coverage, and backend divergence.

## Important correctness decisions

### Scenario machinery is not part of the audit engine

`reqgraph-scenarios` depends on `reqgraph`, but `reqgraph-core` never imports the scenario package. Production consumers can use the engine without installing generators, corpus tooling, or coverage planners.

### Domain-neutral kernels still execute through production semantics

Kernels are not solved by a separate toy engine. They materialize into normal versioned academic requirement programs and evidence snapshots before entering the compiler, eligibility, allocation, validation, and explanation pipeline.

### Solver disagreement is interpreted through an explicit contract

An intentionally weak greedy baseline is expected to fail on some adversarial cases. Scenarios therefore declare required and forbidden divergence codes rather than assuming all disagreement is a regression.

### Coverage is semantic, not manually asserted line coverage

Coverage signatures are derived from executable artifacts wherever possible. A fixture label alone cannot claim that a graph motif, uncertainty state, policy operation, or solver capability was exercised.

### Equivalent executions compare normalized evidence aliases

Semantic diff maps canonical evidence IDs back to their selected source attempts, preventing harmless canonicalization or input-order transformations from appearing as assignment changes.

## Built-in corpus

```text
REQ-001  exact requirement composition
ELG-001  eligibility predicate behavior
ALC-002  alternating-path greedy counterexample
CON-001  exclusive capacity
AGG-001  credit aggregate
EVD-001  repeat normalization
POL-001  minimum-grade policy
EXC-001  waiver overlay
VER-001  temporal program behavior
UNK-001  unknown eligibility
OBJ-001  symmetric deterministic objective
EXP-001  explanation obligation
```

All twelve scenarios execute successfully under their declared oracle contracts.

## Bounded-universe baseline

For two requirements and two evidence items, while requiring every requirement to have at least one candidate:

```text
labeled graphs:             16
accepted labeled graphs:     9
non-isomorphic graphs:       4
feasible representatives:    3
infeasible representatives:  1
```

## Dependency-gated paths

Django endpoint runtime tests, optional OR-Tools CP-SAT parity tests, and the complete Vite production build require their external dependencies. The repository CI remains configured to install and execute those paths. Local release validation records any unavailable dependencies explicitly rather than treating them as successful runs.

## Main added modules

```text
reqgraph_scenarios/models.py
reqgraph_scenarios/registry.py
reqgraph_scenarios/materialize.py
reqgraph_scenarios/execution.py
reqgraph_scenarios/generators.py
reqgraph_scenarios/transformations.py
reqgraph_scenarios/enumeration.py
reqgraph_scenarios/shrinking.py
reqgraph_scenarios/diffing.py
reqgraph_scenarios/coverage.py
reqgraph_scenarios/corpus.py
reqgraph_scenarios/schemas.py
reqgraph_scenarios/cli.py
```

## Deferred work

Milestone D intentionally leaves future-course planning, SIS ingestion, natural-language catalog extraction, persistent multi-user workspace models, distributed generation workers, and large-universe parallel enumeration to later projects or milestones.

## Release validation

```text
Collected tests:                    70
Passed tests:                       66
Dependency-gated skips:              4
Aggregate Python statement coverage: 80%
Milestone A validator:              passed
Milestone B validator:              passed
Milestone C validator:              passed
Milestone D validator:              passed
Built-in corpus executions:         12/12 passed
Represented semantic families:      12/12
2×2 non-isomorphic universe:         4 representatives
Public JSON Schemas:                41
Python byte-compilation:            passed
Scenario module CLI smoke tests:    passed
TypeScript/TSX transpilation:       15/15 passed
Strict Studio contract check:       passed
Core wheel build:                   passed
Scenario wheel build:               passed
```

Dependency-gated skips:

- the Django API runtime module because Django is not installed locally;
- three CP-SAT parity tests because OR-Tools is not installed locally.

Wheel artifacts built during release validation:

```text
reqgraph-0.4.0-py3-none-any.whl
SHA-256 b247547a784fe4750ae02b74f1e6658b8b2830cf9f98e632e2d6cfa231b58336

reqgraph_scenarios-0.4.0-py3-none-any.whl
SHA-256 c306d3c2c12d38b9257780b37a2d256330d86a586e8795dbd04a0b4d93918d57
```

The wheel metadata contains the `reqgraph-scenarios` console entry point. The same command path was exercised through `python -m reqgraph_scenarios`; an isolated no-dependency wheel environment could not execute it because PyYAML was intentionally not copied into that environment. Normal installation resolves PyYAML through the required `reqgraph` dependency.
