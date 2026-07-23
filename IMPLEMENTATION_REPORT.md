# Milestone B Implementation Report

## Delivered

Milestone A remains intact and Milestone B adds Phases 6–9:

- allocation-problem compilation with demands, capacities, connected components, topology classification, evidence-flexibility metadata, and bounded state estimates;
- deterministic greedy, bounded exhaustive, minimum-cost matching, and optional CP-SAT backends behind a shared protocol;
- automatic authoritative backend selection with explicit capability contracts;
- independent solution validation;
- structured objective vectors, canonical assignment keys, traces, statistics, runs, and semantic comparison artifacts;
- solver-oriented CLI and Django API operations;
- Studio solver controls, backend cards, graph assignment overlays, traces, validation findings, and semantic-divergence inspection;
- eight additional public JSON Schemas;
- canonical alternating-path greedy-failure examples and four new ADRs.

## Validation completed in the build environment

- Core semantic suite: **39 passed, 3 dependency-gated CP-SAT tests skipped**.
- Complete configured suite: **39 passed, 4 skipped**; the additional skip is the dependency-gated Django API suite.
- The matching backend was exhaustively checked against the exhaustive oracle across all **673 nonempty bipartite eligibility graphs under both enabled and disabled flexibility-preservation profiles** with one to three evidence vertices and one to three requirement vertices.
- Canonical alternating-path case:
  - greedy: `unsatisfied`;
  - exhaustive: `satisfied`, optimal, independently valid;
  - matching: `satisfied`, optimal, independently valid;
  - auto: selected matching and returned `satisfied`.
- Milestone A regression validation passed.
- Milestone B semantic validation passed.
- All **13** public JSON Schemas exported successfully.
- Python byte-compilation passed.
- CLI `solve` and `compare` smoke tests passed.
- TypeScript/TSX transpilation passed for all Studio source files and Vite configuration.
- Aggregate Python coverage was **78%**, including the locally unexecuted optional CP-SAT implementation and command/schema wrappers. The locally executable engine surface, excluding those dependency-gated or declarative wrappers, measured **93.70%** statement coverage.

## Deterministic solver conformance

A bounded differential sweep discovered that a conventional summed edge-rank cost could select a different primary matching than the exhaustive backend when several solutions had the same semantic objective. The matching cost model now encodes:

1. maximum assignment cardinality;
2. minimum evidence-flexibility cost; and
3. the exact canonical lexicographic assignment key.

The 1,346-run bounded conformance test across 673 graph structures and two objective profiles permanently verifies objective and canonical-key parity with exhaustive solving throughout matching's declared capability region.

## CP-SAT validation status

The CP-SAT implementation is complete behind the optional `solver` extra. It uses staged lexicographic optimization matching `ObjectiveVector`, followed by exact canonical tuple resolution. Its v1 capability contract explicitly declines eligibility graphs containing `UNKNOWN` edges because indeterminate optimization has not yet been encoded.

The packaging environment does not contain OR-Tools, so three runtime parity tests are skipped locally and run automatically wherever the `solver` extra is installed. The non-runtime capability boundary was validated locally: CP-SAT returns structured `UNSUPPORTED` diagnostics when the dependency is absent or the problem contains unknown eligibility, while automatic selection uses matching or bounded exhaustive solving where valid.

## Dependency-limited checks

Django and the Studio npm dependency tree were not preinstalled in the packaging environment. Their test/build definitions are included in CI and in the acceptance commands. The Django test module skips explicitly when Django is absent; the Studio source was syntax-transpiled with the available TypeScript compiler, but a full Vite production bundle could not be executed without package installation.

## Delta package policy

The Milestone B zip contains only files that are new or changed relative to the delivered Milestone A repository. Paths are repository-relative so the archive can be overlaid directly onto the existing checkout. Deleted paths, if any, are recorded separately in the delta manifest rather than represented as empty archive entries.
