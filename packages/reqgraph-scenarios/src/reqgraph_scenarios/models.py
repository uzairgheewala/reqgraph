from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from reqgraph.allocation import (
    AllocationRun,
    ObjectiveProfile,
    SolveLimits,
    SolverBackendName,
)
from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, FrozenModel, SemanticId, VersionId
from reqgraph.evidence import AttemptStatus, EvidenceOrigin, EvidenceSnapshot
from reqgraph.exceptions import ExceptionSetVersion
from reqgraph.outcomes import OutcomeStatus
from reqgraph.policies import AcademicPolicySet, PolicyStack
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.temporal import TemporalContext


class ScenarioFamily(StrEnum):
    REQUIREMENT = "REQ"
    ELIGIBILITY = "ELG"
    ALLOCATION = "ALC"
    CONSUMPTION = "CON"
    AGGREGATION = "AGG"
    EVIDENCE = "EVD"
    POLICY = "POL"
    EXCEPTION = "EXC"
    VERSIONING = "VER"
    UNCERTAINTY = "UNK"
    OBJECTIVE = "OBJ"
    EXPLANATION = "EXP"


class ConstructionMode(StrEnum):
    KERNEL = "kernel"
    EXPLICIT = "explicit"
    DERIVED = "derived"
    GENERATED = "generated"


class QueryKind(StrEnum):
    AUDIT = "audit"
    SOLVE = "solve"
    COMPARE_BACKENDS = "compare_backends"


class OracleKind(StrEnum):
    EXPECTATION = "expectation"
    EXHAUSTIVE = "exhaustive"
    DIFFERENTIAL = "differential"
    METAMORPHIC = "metamorphic"


class ScenarioRunStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    INVALID = "invalid"
    UNSUPPORTED = "unsupported"


class TransformationKind(StrEnum):
    REORDER = "reorder"
    RENAME = "rename"
    ADD_IRRELEVANT_EVIDENCE = "add_irrelevant_evidence"
    ADD_ELIGIBLE_EVIDENCE = "add_eligible_evidence"
    REMOVE_EVIDENCE = "remove_evidence"
    REMOVE_ELIGIBILITY_EDGE = "remove_eligibility_edge"
    CLONE_EQUIVALENT_EVIDENCE = "clone_equivalent_evidence"
    SCALE_DISCONNECTED = "scale_disconnected"


class MetamorphicRelation(StrEnum):
    EQUIVALENT = "equivalent"
    NON_DECREASING = "non_decreasing"
    NON_INCREASING = "non_increasing"
    MAY_CHANGE = "may_change"


class KernelRequirement(FrozenModel):
    requirement_id: SemanticId
    demand: int = Field(default=1, ge=0)
    distinct_by: Literal["course", "attempt", "subject"] = "course"
    scope_id: SemanticId = "program"
    consumption_dimension: SemanticId = "exclusive_slot"
    priority_weight: int = Field(default=1, ge=0)
    label: str | None = None


class KernelEvidence(FrozenModel):
    evidence_id: SemanticId
    course_id: SemanticId | None = None
    subject: str = "GEN"
    number: str | None = None
    status: AttemptStatus = AttemptStatus.COMPLETED
    grade: str | None = "A"
    units: float = Field(default=4.0, ge=0)
    origin: EvidenceOrigin = EvidenceOrigin.HOME
    residency: str | None = "home"
    label: str | None = None


class KernelEligibility(FrozenModel):
    evidence_id: SemanticId
    requirement_id: SemanticId
    state: Literal["eligible", "unknown", "ineligible"] = "eligible"
    reason: str | None = None


class KernelOverlap(FrozenModel):
    left_scope_id: SemanticId
    right_scope_id: SemanticId
    max_shared: int = Field(default=0, ge=0)
    mode: Literal["prohibited", "bounded", "allowed", "discouraged"] = "bounded"


class SemanticKernel(FrozenModel):
    schema_version: Literal["semantic-kernel.v1"] = "semantic-kernel.v1"
    kernel_id: SemanticId
    title: str
    requirements: tuple[KernelRequirement, ...]
    evidence: tuple[KernelEvidence, ...]
    eligibility: tuple[KernelEligibility, ...]
    root_kind: Literal["all_of", "any_of", "at_least"] = "all_of"
    root_count: int | None = Field(default=None, ge=0)
    overlaps: tuple[KernelOverlap, ...] = ()

    @model_validator(mode="after")
    def validate_references(self) -> "SemanticKernel":
        requirement_ids = [item.requirement_id for item in self.requirements]
        evidence_ids = [item.evidence_id for item in self.evidence]
        if not requirement_ids:
            raise ValueError("semantic kernel requires at least one requirement")
        if len(requirement_ids) != len(set(requirement_ids)):
            raise ValueError("semantic kernel requirement IDs must be unique")
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("semantic kernel evidence IDs must be unique")
        requirement_set = set(requirement_ids)
        evidence_set = set(evidence_ids)
        edge_keys: set[tuple[str, str]] = set()
        for edge in self.eligibility:
            if edge.requirement_id not in requirement_set:
                raise ValueError(f"eligibility references unknown requirement {edge.requirement_id}")
            if edge.evidence_id not in evidence_set:
                raise ValueError(f"eligibility references unknown evidence {edge.evidence_id}")
            key = (edge.evidence_id, edge.requirement_id)
            if key in edge_keys:
                raise ValueError(f"duplicate eligibility relation {key}")
            edge_keys.add(key)
        if self.root_kind == "at_least":
            if self.root_count is None:
                raise ValueError("root_count is required for at_least kernels")
            if self.root_count > len(self.requirements):
                raise ValueError("root_count cannot exceed requirement count")
        return self


class WorldSpec(FrozenModel):
    program: RequirementProgramVersion
    evidence: EvidenceSnapshot
    policies: AcademicPolicySet = AcademicPolicySet()
    policy_stack: PolicyStack | None = None
    exceptions: ExceptionSetVersion = ExceptionSetVersion()
    context: TemporalContext = TemporalContext()


class ScenarioIntent(FrozenModel):
    families: frozenset[ScenarioFamily]
    behaviors_under_test: frozenset[str] = frozenset()
    bug_classes: frozenset[str] = frozenset()
    semantic_claims: tuple[str, ...] = ()


class ScenarioQuery(FrozenModel):
    kind: QueryKind = QueryKind.COMPARE_BACKENDS


class ExecutionProfile(FrozenModel):
    profile_id: SemanticId
    backend: SolverBackendName = SolverBackendName.AUTO
    objective: ObjectiveProfile = ObjectiveProfile()
    limits: SolveLimits = SolveLimits()


class ExpectedAssignment(FrozenModel):
    evidence_id: SemanticId
    requirement_id: SemanticId

    @property
    def key(self) -> tuple[str, str]:
        return self.evidence_id, self.requirement_id


class ExpectationContract(FrozenModel):
    allowed_root_statuses: frozenset[OutcomeStatus] = frozenset()
    required_assignments: tuple[ExpectedAssignment, ...] = ()
    forbidden_assignments: tuple[ExpectedAssignment, ...] = ()
    require_valid_solution: bool = True
    require_optimal: bool = False
    require_backend_agreement: bool = False
    required_divergence_codes: frozenset[str] = frozenset()
    forbidden_divergence_codes: frozenset[str] = frozenset()
    required_diagnostic_codes: frozenset[str] = frozenset()
    required_explanation_codes: frozenset[str] = frozenset()


class OracleSpec(FrozenModel):
    kinds: frozenset[OracleKind] = frozenset({OracleKind.EXPECTATION})
    authoritative_backend: SolverBackendName = SolverBackendName.EXHAUSTIVE
    compare_backends: tuple[SolverBackendName, ...] = (
        SolverBackendName.GREEDY,
        SolverBackendName.EXHAUSTIVE,
        SolverBackendName.MATCHING,
    )


class ConstructionSpec(FrozenModel):
    mode: ConstructionMode
    kernel: SemanticKernel | None = None
    world: WorldSpec | None = None
    parent_scenario_ids: tuple[SemanticId, ...] = ()
    transformations: tuple["TransformationSpec", ...] = ()
    seed: int | None = None

    @model_validator(mode="after")
    def validate_payload(self) -> "ConstructionSpec":
        if self.mode in {ConstructionMode.KERNEL, ConstructionMode.GENERATED, ConstructionMode.DERIVED}:
            if self.kernel is None:
                raise ValueError(f"construction mode {self.mode.value} requires kernel")
        if self.mode == ConstructionMode.EXPLICIT and self.world is None:
            raise ValueError("explicit construction requires world")
        return self


class ScenarioSpec(FrozenModel):
    schema_version: Literal["scenario.v1"] = "scenario.v1"
    scenario_id: SemanticId
    version: VersionId = "1"
    title: str
    description: str | None = None
    intent: ScenarioIntent
    construction: ConstructionSpec
    query: ScenarioQuery = ScenarioQuery()
    execution_profiles: tuple[ExecutionProfile, ...] = (
        ExecutionProfile(profile_id="auto", backend=SolverBackendName.AUTO),
    )
    oracle: OracleSpec = OracleSpec()
    expectations: ExpectationContract = ExpectationContract()
    tags: frozenset[str] = frozenset()
    created_at: datetime | None = None


class TransformationSpec(FrozenModel):
    kind: TransformationKind
    relation: MetamorphicRelation = MetamorphicRelation.MAY_CHANGE
    parameters: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


ConstructionSpec.model_rebuild()


class MaterializedScenario(FrozenModel):
    schema_version: Literal["materialized-scenario.v1"] = "materialized-scenario.v1"
    scenario_id: SemanticId
    world: WorldSpec
    source_kernel: SemanticKernel | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str


class ExpectationFinding(FrozenModel):
    code: str
    passed: bool
    message: str
    details: dict[str, object] = Field(default_factory=dict)


class OracleResult(FrozenModel):
    kinds: frozenset[OracleKind]
    passed: bool
    findings: tuple[ExpectationFinding, ...]
    authoritative_run: AllocationRun | None = None
    differential_divergences: tuple[dict[str, object], ...] = ()


class CoverageSignature(FrozenModel):
    schema_version: Literal["coverage-signature.v1"] = "coverage-signature.v1"
    families: frozenset[ScenarioFamily]
    requirement_primitives: frozenset[str] = frozenset()
    requirement_topologies: frozenset[str] = frozenset()
    evidence_families: frozenset[str] = frozenset()
    eligibility_motifs: frozenset[str] = frozenset()
    consumption_dimensions: frozenset[str] = frozenset()
    policy_families: frozenset[str] = frozenset()
    exception_operations: frozenset[str] = frozenset()
    objective_conditions: frozenset[str] = frozenset()
    temporal_conditions: frozenset[str] = frozenset()
    information_states: frozenset[str] = frozenset()
    expected_statuses: frozenset[str] = frozenset()
    solver_capabilities: frozenset[str] = frozenset()
    scale_bucket: Literal["micro", "small", "medium", "large", "adversarial"] = "micro"


class ScenarioExecution(FrozenModel):
    schema_version: Literal["scenario-execution.v1"] = "scenario-execution.v1"
    scenario: ScenarioSpec
    materialized: MaterializedScenario
    runs: tuple[AllocationRun, ...]
    oracle: OracleResult
    coverage: CoverageSignature
    status: ScenarioRunStatus
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str


class ScenarioDiffEntry(FrozenModel):
    path: str
    category: Literal[
        "construction",
        "world",
        "status",
        "objective",
        "assignment",
        "diagnostic",
        "coverage",
    ]
    left: object | None = None
    right: object | None = None
    message: str


class ScenarioSemanticDiff(FrozenModel):
    schema_version: Literal["scenario-semantic-diff.v1"] = "scenario-semantic-diff.v1"
    equivalent: bool
    first_divergence: ScenarioDiffEntry | None = None
    divergences: tuple[ScenarioDiffEntry, ...] = ()
    semantic_fingerprint: str


class GeneratorSpec(FrozenModel):
    schema_version: Literal["scenario-generator.v1"] = "scenario-generator.v1"
    generator_id: SemanticId = "bipartite-random"
    requirement_count: int = Field(default=2, ge=1, le=8)
    evidence_count: int = Field(default=2, ge=0, le=12)
    edge_probability: float = Field(default=0.5, ge=0, le=1)
    demand_min: int = Field(default=1, ge=0, le=6)
    demand_max: int = Field(default=1, ge=0, le=6)
    ensure_requirement_candidates: bool = True
    ensure_evidence_candidates: bool = False
    motif: Literal[
        "random",
        "alternating_path",
        "hall_deficiency",
        "symmetric",
        "disconnected",
        "fork",
        "join",
    ] = "random"
    seed: int = 0

    @model_validator(mode="after")
    def validate_demand(self) -> "GeneratorSpec":
        if self.demand_min > self.demand_max:
            raise ValueError("demand_min must be <= demand_max")
        return self


class TransformationRequest(FrozenModel):
    scenario: ScenarioSpec
    transformation: TransformationSpec


class ShrinkRequest(FrozenModel):
    scenario: ScenarioSpec
    failure_kind: Literal["expectation", "differential"] = "expectation"
    max_iterations: int = Field(default=100, ge=1, le=10_000)


class ShrinkResult(FrozenModel):
    schema_version: Literal["scenario-shrink-result.v1"] = "scenario-shrink-result.v1"
    original: ScenarioSpec
    minimized: ScenarioSpec
    iterations: int = Field(ge=0)
    removed_requirements: int = Field(ge=0)
    removed_evidence: int = Field(ge=0)
    removed_edges: int = Field(ge=0)
    failure_preserved: bool
    execution: ScenarioExecution


class BoundedUniverseSpec(FrozenModel):
    schema_version: Literal["bounded-universe.v1"] = "bounded-universe.v1"
    requirement_count: int = Field(default=2, ge=1, le=4)
    evidence_count: int = Field(default=2, ge=0, le=5)
    require_covered_requirements: bool = True
    require_covered_evidence: bool = False
    include_empty_graph: bool = False
    max_labeled_graphs: int = Field(default=1_000_000, ge=1)
    materialize_scenarios: bool = False


class UniverseGraphRecord(FrozenModel):
    canonical_key: str
    edge_count: int = Field(ge=0)
    motifs: frozenset[str]
    feasible: bool
    optimal_status: str
    scenario: ScenarioSpec | None = None


class BoundedUniverseResult(FrozenModel):
    schema_version: Literal["bounded-universe-result.v1"] = "bounded-universe-result.v1"
    spec: BoundedUniverseSpec
    labeled_graph_count: int = Field(ge=0)
    accepted_labeled_graph_count: int = Field(ge=0)
    non_isomorphic_graph_count: int = Field(ge=0)
    feasible_count: int = Field(ge=0)
    infeasible_count: int = Field(ge=0)
    motif_counts: dict[str, int]
    graphs: tuple[UniverseGraphRecord, ...]
    semantic_fingerprint: str


class CoverageObservation(FrozenModel):
    scenario_id: SemanticId
    execution_fingerprint: str
    signature: CoverageSignature
    passed: bool


class CoverageLedger(FrozenModel):
    schema_version: Literal["coverage-ledger.v1"] = "coverage-ledger.v1"
    observations: tuple[CoverageObservation, ...]
    family_counts: dict[str, int]
    motif_counts: dict[str, int]
    primitive_counts: dict[str, int]
    interaction_counts: dict[str, int]
    status_counts: dict[str, int]
    semantic_fingerprint: str


class CoverageGap(FrozenModel):
    axis: str
    value: str
    priority: int = Field(default=1, ge=1)
    rationale: str
    suggested_generator: GeneratorSpec | None = None


class CoveragePlan(FrozenModel):
    schema_version: Literal["coverage-plan.v1"] = "coverage-plan.v1"
    gaps: tuple[CoverageGap, ...]
    covered_families: tuple[str, ...]
    missing_families: tuple[str, ...]
    semantic_fingerprint: str


def fingerprinted_payload(model: FrozenModel) -> str:
    return semantic_fingerprint(model.model_dump(mode="json", exclude_none=True))
