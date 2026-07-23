# Milestone C — Realistic Audit Semantics

Milestone C implements Phases 10–12 of the ReqGraph plan. It upgrades the correct allocation engine from Milestone B into a versioned, policy-aware, exception-aware, proof-producing academic audit system.

## 1. Delivered semantic surface

### 1.1 Policies

`AcademicPolicySet`, `PolicyLayer`, and `PolicyStack` support:

- repeat-selection behavior;
- in-progress/provisional behavior;
- grade-policy selection;
- default minimum-grade enforcement;
- cross-scope overlap rules;
- transfer-credit limits;
- effective intervals;
- deterministic layer precedence;
- field-level source attribution.

`resolve_policy_stack` produces a versioned `PolicyResolution` containing active and ignored layers, the effective policy, source attribution, diagnostics, and a semantic fingerprint.

### 1.2 Multidimensional consumption

Exclusive allocation capacity is keyed by:

```text
(evidence_id, scope_id, consumption_dimension)
```

This separates local slot consumption from nonexclusive aggregate contribution. The same evidence may legally contribute to credits, GPA, residency, and distinctness while occupying an exclusive program slot. It may occupy slots in separate scopes only when cross-scope overlap policy permits.

### 1.3 Aggregates

Milestone C implements:

- `CreditMinimumNode`;
- `GpaMinimumNode`;
- `DistinctCountNode`;
- completed versus provisional aggregate measurement;
- transfer-credit caps;
- course, attempt, subject, residency, and origin distinctness;
- contribution-level policy provenance.

Aggregate nodes are evaluated independently from exclusive allocation while remaining part of the root requirement outcome and objective vector.

### 1.4 Overlap

`OverlapRule` supports:

- prohibited sharing;
- bounded sharing;
- allowed sharing;
- discouraged sharing with objective penalties;
- symmetric or directional scope pairs;
- effective dates;
- named consumption dimensions.

`SharingPermissionException` can grant targeted additional shared uses for specific evidence or course identities.

### 1.5 Exceptions

`ExceptionSetVersion` supports:

- waivers;
- substitutions;
- exclusions;
- threshold overrides;
- evidence reclassification;
- sharing permissions;
- forced assignments;
- catalog/program-version overrides.

Each exception has a version, priority, effective interval, approval metadata, reason, and provenance. The overlay compiler keeps base and effective artifacts separately and emits facts for applied, ignored, and invalid exceptions.

Conflicting active changes to the same semantic field are deterministic and visible. Higher priority wins; stable exception identity and version break ties. The compiler emits `EXC-W002` rather than hiding the conflict.

### 1.6 Temporal semantics

`TemporalContext` and `EffectiveInterval` are used by:

- program versions;
- course versions;
- policy layers;
- overlap and transfer rules;
- exception-set versions;
- individual exceptions.

`run_versioned_audit` selects an effective program and honors active catalog-override exceptions before compilation. Historical replay pins the original temporal context.

### 1.7 Explanation graph

`ExplanationGraph` is composed of immutable `DecisionFact` objects. Categories include:

- outcome;
- eligibility;
- allocation;
- policy;
- exception;
- overlap;
- objective;
- uncertainty.

The graph contains an explicit `ROOT_OUTCOME` fact and retains references to requirements, evidence, policies, exceptions, and provenance. Audience projections are derived views for students, advisors, administrators, and developers.

### 1.8 Audit certificates

A certificate is issued only when a primary solution exists and passes independent validation. It records:

- input fingerprints;
- temporal context;
- governing program and catalog versions;
- backend and solve status;
- objective profile;
- canonical assignments;
- root outcome;
- contribution-ledger fingerprint;
- explanation-graph fingerprint;
- validation result;
- diagnostics.

Certificates can be replayed and compared semantically. Comparison identifies status, program-version, assignment, outcome, policy, exception, evidence, and backend divergences.

## 2. Runtime pipeline

```text
compile base program
    ↓
resolve policy stack
    ↓
apply non-destructive exception overlay
    ↓
compile effective program
    ↓
build eligibility graph
    ↓
build multidimensional allocation problem
    ↓
solve and independently validate
    ↓
build contribution ledger
    ↓
build explanation graph and projections
    ↓
build audit certificate
```

Every material artifact is fingerprinted. No human-readable explanation is used as a solver input or certificate authority.

## 3. Studio additions

The Studio now exposes five editable semantic documents:

- program;
- evidence;
- policies;
- exceptions;
- temporal context.

The graph shows requirement scopes, consumption dimensions, selected assignments, and exception-derived eligibility. Additional workspaces expose:

- multidimensional contribution ledger;
- overlap observations;
- explanation facts and audience projections;
- policy and exception overlays;
- audit certificate metadata and fingerprints;
- certificate replay results.

## 4. API additions

Milestone C adds policy-resolution, exception-overlay, full-audit, replay, certificate-comparison, and explanation-projection endpoints. All earlier execution endpoints accept the same semantic inputs so direct evaluation, solver exploration, and full audits operate against consistent effective semantics.

## 5. Correctness strategy

The Milestone C suite adds adversarial tests for:

- temporal policy precedence;
- completed versus provisional aggregates;
- transfer-credit caps;
- simultaneous aggregate and exclusive contribution;
- prohibited and permitted major/minor overlap;
- waiver and substitution provenance;
- threshold and evidence overlays;
- expired exception behavior;
- deterministic exception conflict resolution;
- historical version selection;
- catalog overrides;
- certificate determinism;
- replay equivalence;
- audience projections;
- uncertainty explanations.

All Milestone A and B compiler, evaluation, greedy, exhaustive, matching, validation, and differential-conformance tests remain part of the same suite.

## 6. Deferred semantics

Milestone C deliberately does not introduce:

- future-term planning;
- prerequisite scheduling;
- arbitrary executable predicates;
- free-form user code inside policies;
- natural-language catalog ingestion;
- institution-specific SIS adapters;
- scenario generation and coverage calculus, which belongs to Milestone D.
