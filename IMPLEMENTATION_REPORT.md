# ReqGraph Milestone C Implementation Report

## Delivery status

Milestone C is implemented as a delta over the Milestone B repository. The delivered archive contains only new or modified files in their original repository-relative paths.

Version identifiers:

```text
Python package: 0.3.0
Semantic milestone: milestone-c.v1
Public JSON schemas: 27
```

## Implemented scope

Milestone C completes the planned realistic-audit layer:

1. **Policies, aggregates, and multidimensional consumption**
   - effective policy stacks and field-source attribution;
   - repeat, grade, provisional, overlap, and transfer-credit policies;
   - credit, GPA, and distinct-value aggregate nodes;
   - scope/dimension-aware exclusive capacity;
   - cross-scope overlap observations and discouraged-overlap objectives;
   - contribution ledger with evidence-level provenance.

2. **Exceptions and temporal semantics**
   - versioned waiver, substitution, exclusion, threshold, reclassification, sharing, forced-assignment, and catalog-override operations;
   - explicit exception priority and deterministic conflict diagnostics;
   - non-destructive base/effective program and evidence overlays;
   - effective intervals for programs, courses, policies, rules, exception sets, and exceptions;
   - temporal version selection and catalog-override-aware selection;
   - rejection of directly supplied program versions outside their effective interval.

3. **Explanations and audit certificates**
   - native decision-fact graph;
   - explicit root-outcome, eligibility, allocation, policy, exception, uncertainty, overlap, and objective facts;
   - student, advisor, administrator, and developer projections;
   - deterministic audit certificates binding all input and derived-artifact fingerprints;
   - replay and semantic certificate comparison.

4. **Application surfaces**
   - Django endpoints for policy resolution, exception overlays, full audit, replay, certificate comparison, and explanation projection;
   - CLI audit, replay, and certificate-comparison commands;
   - Studio editors for program, evidence, policy, exception, and temporal-context artifacts;
   - Studio contribution, explanation, overlay, certificate, and replay workspaces.

## Important correctness decisions

### Evidence use is not a global boolean

Capacity is enforced per:

```text
(evidence_id, scope_id, consumption_dimension)
```

Aggregate contribution is separately recorded. This allows one course to contribute to total credits, GPA, and distinctness while occupying an exclusive slot, without permitting unauthorized major/minor sharing.

### Policy and exception application is non-destructive

The system retains base and effective semantic artifacts. Every exception is classified as applied, ignored, or invalid. Conflicting field overrides emit `EXC-W002`; they do not silently depend on source order.

### Historical semantics are explicit

Audit date and requested versions are explicit inputs. A historical certificate reuses its original temporal context. Direct audit/solve/evaluate requests reject a program version that is not effective for that date.

### Explanation prose is not authoritative

The authoritative artifact is the structured explanation graph. Human-facing projections are derived from the graph, while the certificate binds its fingerprint.

## Validation completed

### Python semantic and regression suite

```text
58 passed
4 dependency-gated skips
```

The skipped paths are:

- Django API runtime suite, because Django is unavailable in the execution environment;
- three OR-Tools CP-SAT runtime parity tests, because OR-Tools is unavailable.

Attempts to install both dependencies were made, but the configured internal package index returned no matching distributions.

### Solver conformance retained from Milestone B

The bounded matching/exhaustive differential test still evaluates:

```text
673 nonempty bipartite graph structures
× 2 objective profiles
= 1,346 exact comparisons
```

All comparisons agree on semantic objective vectors and canonical primary assignments.

### Coverage

```text
Aggregate reqgraph statement coverage: 78%
Non-optional runtime surface, excluding CLI/schema emitters and dependency-gated CP-SAT: approximately 89%
```

The aggregate percentage includes unexecuted command dispatch, schema-registry accessors, and most CP-SAT lines that cannot execute without OR-Tools.

### Additional acceptance checks

- Milestone A validator passed;
- Milestone B validator passed;
- Milestone C validator passed;
- Python byte-compilation passed;
- 27 JSON Schemas exported successfully;
- CLI full-audit smoke test returned `satisfied` and `certified`;
- CLI replay reproduced the certificate with zero divergences;
- TypeScript/TSX transpilation passed for 13 source files;
- strict Studio type-checking passed using temporary external-module declarations;
- Python wheel `reqgraph-0.3.0-py3-none-any.whl` built successfully with `pip wheel`;
- source tree contains no generated bytecode, build directories, coverage files, or dependency caches.

## Dependency-gated validation

The repository CI remains configured to install:

```text
Django >= 6.0, < 6.1
OR-Tools >= 9.14, < 10
```

and then execute the Django API tests, CP-SAT parity tests, full Vite build, schema-drift check, and all three milestone validators. Those runtime checks could not be reproduced locally because the environment's package indexes contained neither dependency and the Studio's npm packages were not installed.

## Main added modules

```text
reqgraph/temporal.py
reqgraph/policies.py
reqgraph/exceptions.py
reqgraph/aggregates.py
reqgraph/contributions.py
reqgraph/explanations.py
reqgraph/certificates.py
reqgraph/audit.py
```

## Main public artifacts

```text
AcademicPolicySet
PolicyStack
PolicyResolution
ExceptionSetVersion
ExceptionOverlayArtifact
TemporalContext
ContributionLedger
ExplanationGraph
ExplanationProjection
AuditResult
AuditCertificate
AuditReplayResult
CertificateComparison
```

## Deferred work

Milestone C intentionally leaves the following to later milestones:

- scenario language and semantic-kernel corpus;
- constrained generation and transformations;
- bounded-universe enumeration beyond solver conformance;
- failure shrinking and coverage ledger;
- future-course and term planning;
- institution integrations and persistent workspace models;
- natural-language catalog ingestion.
