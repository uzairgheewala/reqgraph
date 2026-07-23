# Milestone A Implementation

Milestone A covers Phases 0–5 from the architecture plan and leaves a complete author → compile → visualize → evaluate → explain loop.

## Phase 0 — Constitution

Delivered:

- monorepo boundaries;
- pure-core dependency rule;
- immutable Pydantic semantic models;
- explicit schema versions;
- ADR set;
- lint, type, test, and build configuration.

## Phase 1 — Canonical substrate and Studio shell

Delivered:

- semantic IDs and source spans;
- structured diagnostics;
- canonical JSON and SHA-256 fingerprints;
- schema registry;
- Django health/version/schema endpoints;
- React Studio shell and editor tabs.

## Phase 2 — Requirement IR

Delivered node kinds:

- `exact_course`;
- `course_selector`;
- `course_group`;
- `all_of`;
- `any_of`;
- `at_least`;
- `at_most`;
- `exactly`;
- `course_count`;
- `credit_minimum`.

The Studio renders the normalized requirement tree using React Flow.

## Phase 3 — Evidence and direct evaluation

Delivered:

- course attempts and snapshots;
- completed, in-progress, failed, withdrawn, and pending states;
- structured requirement outcomes;
- satisfied, unsatisfied, indeterminate, and provisional results;
- explanation facts.

## Phase 4 — Compiler

Pipeline:

1. parse;
2. Pydantic structural validation;
3. symbol validation for courses and groups;
4. semantic diagnostics;
5. normalization;
6. capability extraction;
7. fingerprinting.

Current normalization flattens nested homogeneous `all_of` and `any_of` nodes and canonicalizes child ordering.

## Phase 5 — Evidence normalization and eligibility

Delivered:

- repeat grouping;
- highest-grade, latest, and all-attempt policies;
- canonical evidence;
- eligibility graph;
- positive, negative, and unknown predicate facts;
- visual eligibility overlays.

## Acceptance commands

```bash
pip install -e '.[dev,server]'
python tooling/export_schemas.py
pytest
reqgraph compile examples/minimal/program.yaml
reqgraph evaluate examples/minimal/program.yaml examples/minimal/evidence.yaml
cd apps/studio && npm install && npm run build
```

## Deliberate Milestone A boundaries

- No contested allocation solver.
- No overlap or multi-dimensional consumption.
- No student-specific exception overlays.
- No historical catalog replay.
- No durable database workspace models.
- No scenario calculus or coverage ledger.

The direct evaluator detects obvious contested evidence under a root `all_of` and returns `EVAL-W001: ALLOCATION_REQUIRED` rather than double-counting silently.
