# Milestone B Implementation

Milestone B covers Phases 6–9 and turns Milestone A's contested-evidence safety boundary into a validated allocation engine.

## Phase 6 — Allocation problem and greedy baseline

Delivered:

- versioned `AllocationProblem` artifact;
- exclusive leaf demands and evidence capacity one;
- course- versus attempt-distinct course-count semantics;
- candidate-edge state estimate;
- connected-component analysis;
- topology classification;
- deterministic first-fit greedy backend;
- step-level greedy trace;
- Studio assignment overlays and solver controls.

Greedy is deliberately non-authoritative. It exists to reveal why local first-fit decisions fail.

## Phase 7 — Exhaustive oracle and validator

Delivered:

- bounded exact assignment enumeration;
- state and wall-time limits;
- all equivalent optimal solutions up to a configured bound;
- deterministic canonical primary solution;
- independent validation of assignments, capacities, distinctness, outcomes, and objectives;
- semantic solver comparison and divergence artifacts.

The exhaustive backend is the correctness oracle for small generated and curated scenarios.

## Phase 8 — Specialized matching

Delivered:

- explicit matching capability region;
- minimum-cost maximum bipartite matching;
- alternating-path reassignment;
- flexibility-aware assignment costs;
- exact canonical lexicographic tie-breaking;
- deterministic path traces;
- exhaustive bounded conformance over all 673 nonempty graphs up to 3×3 under two objective profiles;
- automatic selection for all-of, unit-demand, completed-evidence problems.

Matching declines nested choice, multi-demand, or provisional cases rather than silently broadening its semantics.

## Phase 9 — CP-SAT and objective model

Delivered:

- optional OR-Tools CP-SAT backend;
- assignment variables and evidence capacities;
- course-distinct demand constraints;
- completed and provisional satisfaction layers;
- reified `all_of`, `any_of`, `at_least`, `at_most`, and `exactly` semantics;
- nonexclusive credit aggregates;
- deterministic single-worker configuration;
- staged optimization that exactly follows the semantic objective vector;
- exact canonical tuple resolution after semantic optima are fixed;
- shared total solve limit across all optimization and tie-breaking phases;
- explicit optimal, feasible-limit, infeasible, unsupported, and error states.

CP-SAT v1 supports fully known eligibility graphs and explicitly declines `UNKNOWN` eligibility until indeterminate-state optimization is represented. When OR-Tools is absent, the backend returns `CPS-E001` and automatic selection falls back to matching or bounded exhaustive solving when safe. Conditional parity tests compare CP-SAT with the exhaustive oracle wherever the optional dependency is installed.

## Public artifacts

Milestone B adds schemas for:

- `allocation-problem.v1`;
- `allocation-solution.v1`;
- `solution-set.v1`;
- `solution-validation.v1`;
- `allocation-run.v1`;
- `solver-comparison.v1`;
- `program-solve-result.v1`;
- `program-solver-comparison.v1`.

## New API endpoints

```text
POST /api/allocations/build
POST /api/solvers/run
POST /api/solvers/compare
```

## CLI examples

```bash
reqgraph solve \
  examples/adversarial/alternating-path-program.yaml \
  examples/adversarial/alternating-path-evidence.yaml \
  --backend auto

reqgraph compare \
  examples/adversarial/alternating-path-program.yaml \
  examples/adversarial/alternating-path-evidence.yaml
```

## Acceptance commands

```bash
pip install -e '.[dev,server,solver]'
python tooling/export_schemas.py
pytest --cov=reqgraph --cov-report=term-missing
python tooling/validate_milestone_b.py
reqgraph solve examples/adversarial/alternating-path-program.yaml examples/adversarial/alternating-path-evidence.yaml --backend matching
reqgraph compare examples/adversarial/alternating-path-program.yaml examples/adversarial/alternating-path-evidence.yaml
cd apps/studio && npm install && npm run build
```

## Deliberate Milestone B boundaries

- no cross-scope overlap policy beyond global exclusive evidence capacity;
- no multi-dimensional course consumption ledger;
- no student-specific exceptions;
- no historical catalog replay;
- no scenario generator or coverage ledger;
- no persisted execution database.

Those remain Milestones C and D concerns.


## Local validation summary

```text
Core semantic suite:       39 passed, 3 optional CP-SAT skips
Configured repository run: 39 passed, 4 dependency-gated skips
Matching bounded sweep:    1,346 / 1,346 graph/profile runs agree
Public schemas:            13 exported
TypeScript transpilation:  10 / 10 files passed
Aggregate Python coverage: 78%
Executable engine surface: 93.70% (excluding optional/declarative wrappers)
```
