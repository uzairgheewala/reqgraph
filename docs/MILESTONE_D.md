# Milestone D — Scenario calculus and semantic-universe exploration

Milestone D turns ReqGraph's realistic audit engine into a systematic verification laboratory. It adds a domain-neutral scenario language, a representative corpus, constrained generation, semantics-aware transformations, bounded exhaustive enumeration, differential oracles, failure shrinking, semantic diffing, and a coverage ledger with actionable gap planning.

## Delivered architecture

```text
ScenarioSpec / SemanticKernel
        ↓
Academic materializer
        ↓
ReqGraph compiler and audit engine
        ↓
Execution profiles and authoritative oracle
        ↓
Expectation and differential findings
        ↓
Coverage signature and semantic fingerprint
```

The implementation is a standalone package:

```text
reqgraph-core  ←  reqgraph-scenarios
      ↑                 ↑
      └──── server / Studio ────┘
```

`reqgraph-core` remains independent of scenario-generation and testing machinery.

## Scenario contract

`ScenarioSpec` records:

- stable scenario identity and version;
- semantic intent and one or more scenario families;
- explicit, generated, derived, or kernel construction;
- the materialized world or abstract `SemanticKernel`;
- query and execution profiles;
- oracle backends;
- required and forbidden outcomes, assignments, diagnostics, explanation facts, and differential divergence codes;
- transformation lineage, tags, and generation seed.

A `SemanticKernel` defines only the domain-neutral behavior required for an allocation case:

- requirement demand, scope, distinctness, and consumption dimension;
- evidence capacity and attributes;
- eligible, ineligible, and unknown relations;
- root composition;
- cross-scope overlap restrictions.

The materializer produces normal versioned ReqGraph programs, evidence, policies, exceptions, and temporal context. Solvers never receive a special testing-only representation.

## Family registry

The stable family registry covers:

| Family | Scope |
|---|---|
| `REQ` | Requirement composition and normalization |
| `ELG` | Eligibility and predicate provenance |
| `ALC` | Contested allocation and matching motifs |
| `CON` | Consumption dimensions and overlap |
| `AGG` | Credit, GPA, and distinct-value aggregates |
| `EVD` | Evidence normalization and repeat behavior |
| `POL` | Policy resolution and precedence |
| `EXC` | Exception overlays |
| `VER` | Temporal and version semantics |
| `UNK` | Unknown and indeterminate information |
| `OBJ` | Objective ordering and deterministic ties |
| `EXP` | Explanation obligations |

The built-in corpus includes one executable seed for every family. Each seed is intentionally small and may be cloned or transformed into academic variants.

## Oracle ladder

Milestone D supports:

1. schema and materialization validation;
2. explicit expectation checks;
3. bounded exhaustive authoritative solving;
4. differential comparison across greedy, exhaustive, matching, and compatible optional CP-SAT runs;
5. independent allocation validation inherited from Milestone B;
6. metamorphic comparison between related scenario executions;
7. coverage and bounded-universe observations.

A divergence is not automatically a failure. Scenarios declare required and forbidden divergence codes. For example, `ALC-002` requires the greedy baseline to diverge from authoritative solvers while exhaustive and matching remain valid.

## Generators and transformations

The constrained bipartite generator supports random and named motifs:

- alternating path;
- Hall deficiency;
- symmetric complete candidate regions;
- disconnected components;
- fork;
- join.

Generation is reproducible through a retained seed and bounded requirement/evidence counts.

Implemented transformations include:

- reorder;
- identifier rename;
- add irrelevant evidence;
- add eligible evidence;
- remove evidence;
- remove an eligibility edge;
- clone equivalent evidence;
- scale through disconnected replication.

Each transformation declares an expected relation such as semantic equivalence, non-decreasing satisfaction, non-increasing satisfaction, or unconstrained change.

## Bounded universe

`BoundedUniverseSpec` enumerates every labeled bipartite eligibility graph within configured limits, applies validity filters, deduplicates isomorphic graphs, detects motifs, materializes representative scenarios, and computes authoritative feasibility.

The default two-requirement/two-evidence universe contains:

```text
16 labeled graphs
 9 accepted graphs when every requirement needs a candidate
 4 non-isomorphic graphs
 3 feasible representatives
 1 infeasible representative
```

The bound is guarded by `max_labeled_graphs`; larger exploration must be explicitly requested.

## Shrinking

The shrinker minimizes a failing expectation or differential case by attempting to remove:

- requirements;
- evidence;
- eligibility relations.

Every candidate is revalidated and re-executed. The output records iteration count, removed entities, whether the selected failure predicate survived, and the minimized execution. Minimized cases can be promoted into the permanent corpus.

## Semantic diff and coverage

`ScenarioSemanticDiff` compares semantic executions rather than raw serialization. It reports the first meaningful divergence across:

- construction/world;
- outcome status;
- objective vector;
- assignments;
- diagnostics;
- coverage.

Canonical evidence aliases map normalized IDs back to selected source attempts, preventing harmless normalization differences from appearing as assignment regressions.

`CoverageSignature` is automatically derived from the materialized program, kernel, policies, exceptions, information state, solver capabilities, and result. `CoverageLedger` aggregates family, motif, primitive, interaction, and status counts. `CoveragePlan` identifies missing families and suggests generator configurations for uncovered motifs.

## Server API

Milestone D adds:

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

Core and scenario JSON Schema registries are exposed through the existing schema endpoints.

## Studio Scenario Lab

The Studio now provides a Scenario Lab alongside the audit workbench. It supports:

- YAML `ScenarioSpec` editing;
- built-in corpus selection;
- semantic-kernel graph visualization;
- authoritative assignment overlays;
- backend result and divergence inspection;
- expectation/oracle findings;
- constrained motif generation;
- structured transformations;
- failure shrinking;
- bounded-universe enumeration;
- corpus coverage ledger and gap plan.

## CLI

```bash
reqgraph-scenarios run examples/scenarios/corpus/ALC-002.yaml
reqgraph-scenarios generate --motif alternating_path --requirements 2 --evidence 2 --seed 23
reqgraph-scenarios enumerate --requirements 2 --evidence 2
reqgraph-scenarios corpus --path examples/scenarios/corpus --execute
reqgraph-scenarios shrink failing-scenario.yaml --failure-kind differential
reqgraph-scenarios diff left.yaml right.yaml
```

## Acceptance commands

```bash
python -m pip install -e '.[dev,server,solver]'
python -m pip install --no-deps -e packages/reqgraph-scenarios
python tooling/export_schemas.py
python tooling/export_scenario_corpus.py
pytest
python tooling/validate_milestone_a.py
python tooling/validate_milestone_b.py
python tooling/validate_milestone_c.py
python tooling/validate_milestone_d.py
```

## Deferred scope

Milestone D intentionally does not implement future-course planning, SIS integration, natural-language catalog extraction, persistent production workspaces, or distributed generation workers. Those systems can consume the scenario and coverage contracts without changing the audit engine.
