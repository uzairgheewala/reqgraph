from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable
from enum import StrEnum
from typing import Literal

from pydantic import Field

from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, FrozenModel, Severity
from reqgraph.eligibility import EligibilityGraph, EligibilityState
from reqgraph.outcomes import (
    OutcomeStatus,
    RequirementOutcome,
    evaluate_requirement_outcome,
    iter_outcomes,
    status_rank,
)
from reqgraph.requirements import (
    AllOfNode,
    CourseCountNode,
    CreditMinimumNode,
    RequirementNode,
    RequirementProgramVersion,
)


class AllocationTopology(StrEnum):
    DIRECT = "direct"
    BIPARTITE_MATCHING = "bipartite_matching"
    GENERAL = "general"


class SolverBackendName(StrEnum):
    AUTO = "auto"
    GREEDY = "greedy"
    EXHAUSTIVE = "exhaustive"
    MATCHING = "matching"
    CP_SAT = "cp_sat"


class SolveStatus(StrEnum):
    OPTIMAL = "optimal"
    FEASIBLE = "feasible"
    LIMIT_REACHED = "limit_reached"
    UNSUPPORTED = "unsupported"
    INFEASIBLE = "infeasible"
    ERROR = "error"


class LeafDemand(FrozenModel):
    requirement_id: str
    demand: int = Field(ge=0)
    distinct_by: Literal["course", "attempt"] = "attempt"
    candidate_evidence_ids: tuple[str, ...] = ()
    unknown_evidence_ids: tuple[str, ...] = ()


class AllocationComponent(FrozenModel):
    component_id: str
    requirement_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    edge_count: int = Field(ge=0)


class AllocationProblem(FrozenModel):
    schema_version: Literal["allocation-problem.v1"] = "allocation-problem.v1"
    program: RequirementProgramVersion
    eligibility_graph: EligibilityGraph
    leaf_demands: tuple[LeafDemand, ...]
    exclusive_requirement_ids: tuple[str, ...]
    evidence_flexibility: dict[str, int]
    components: tuple[AllocationComponent, ...]
    topology: AllocationTopology
    estimated_state_count: int = Field(ge=1)
    semantic_fingerprint: str

    def demand_map(self) -> dict[str, LeafDemand]:
        return {item.requirement_id: item for item in self.leaf_demands}

    def evidence_map(self):
        return {item.canonical_id: item for item in self.eligibility_graph.evidence}


class Assignment(FrozenModel):
    evidence_id: str
    requirement_id: str

    @property
    def key(self) -> tuple[str, str]:
        return self.evidence_id, self.requirement_id


class ObjectiveProfile(FrozenModel):
    schema_version: Literal["objective-profile.v1"] = "objective-profile.v1"
    profile_id: str = "default-allocation"
    version: str = "1"
    prefer_completed: bool = True
    preserve_flexible_evidence: bool = True
    minimize_assignments: bool = True


class ObjectiveVector(FrozenModel):
    root_status_rank: int
    progress_score: int
    completed_satisfied_nodes: int
    provisional_satisfied_nodes: int
    scarcity_preservation: int
    assignment_efficiency: int

    def as_tuple(self) -> tuple[int, ...]:
        return (
            self.root_status_rank,
            self.progress_score,
            self.completed_satisfied_nodes,
            self.provisional_satisfied_nodes,
            self.scarcity_preservation,
            self.assignment_efficiency,
        )


class SolverTraceStep(FrozenModel):
    sequence: int = Field(ge=0)
    code: str
    message: str
    evidence_id: str | None = None
    requirement_id: str | None = None
    details: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class SolverStats(FrozenModel):
    states_explored: int = Field(default=0, ge=0)
    candidate_edges: int = Field(default=0, ge=0)
    assignments_selected: int = Field(default=0, ge=0)
    components: int = Field(default=0, ge=0)
    wall_time_ms: float = Field(default=0, ge=0)
    backend_details: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class SupportAssessment(FrozenModel):
    supported: bool
    backend: SolverBackendName
    reasons: tuple[str, ...] = ()
    capability_region: str | None = None


class SolveLimits(FrozenModel):
    max_states: int = Field(default=200_000, ge=1)
    max_solutions: int = Field(default=16, ge=1, le=1_000)
    time_limit_seconds: float = Field(default=10.0, gt=0)


class AllocationSolution(FrozenModel):
    schema_version: Literal["allocation-solution.v1"] = "allocation-solution.v1"
    backend: SolverBackendName
    solve_status: SolveStatus
    is_optimal: bool
    assignments: tuple[Assignment, ...]
    root_outcome: RequirementOutcome
    objective: ObjectiveVector
    canonical_key: tuple[str, ...]
    trace: tuple[SolverTraceStep, ...] = ()
    semantic_fingerprint: str


class SolutionSet(FrozenModel):
    schema_version: Literal["solution-set.v1"] = "solution-set.v1"
    backend: SolverBackendName
    solve_status: SolveStatus
    support: SupportAssessment
    primary: AllocationSolution | None = None
    alternatives: tuple[AllocationSolution, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    stats: SolverStats = SolverStats()


class SolutionValidation(FrozenModel):
    schema_version: Literal["solution-validation.v1"] = "solution-validation.v1"
    valid: bool
    diagnostics: tuple[Diagnostic, ...]
    recomputed_outcome: RequirementOutcome | None = None
    recomputed_objective: ObjectiveVector | None = None


class AllocationRun(FrozenModel):
    schema_version: Literal["allocation-run.v1"] = "allocation-run.v1"
    backend_requested: SolverBackendName
    backend_selected: SolverBackendName
    problem: AllocationProblem
    solution_set: SolutionSet
    validation: SolutionValidation | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str


class SolverDivergence(FrozenModel):
    code: str
    message: str
    backends: tuple[SolverBackendName, ...]
    details: dict[str, object] = Field(default_factory=dict)


class SolverComparison(FrozenModel):
    schema_version: Literal["solver-comparison.v1"] = "solver-comparison.v1"
    runs: tuple[AllocationRun, ...]
    divergences: tuple[SolverDivergence, ...]
    consensus_status: OutcomeStatus | None = None
    semantic_fingerprint: str


def _walk(node: RequirementNode):
    yield node
    for child in getattr(node, "children", ()):
        yield from _walk(child)


def _exclusive_leaf(node: RequirementNode) -> bool:
    return getattr(node, "children", None) is None and not isinstance(node, CreditMinimumNode)


def _demand(node: RequirementNode) -> tuple[int, Literal["course", "attempt"]]:
    if isinstance(node, CourseCountNode):
        return node.count, node.distinct_by
    return 1, "attempt"


def _all_of_only(node: RequirementNode) -> bool:
    children = getattr(node, "children", None)
    if children is None:
        return True
    if not isinstance(node, AllOfNode):
        return False
    return all(_all_of_only(child) for child in children)


def _build_components(
    demands: tuple[LeafDemand, ...],
    candidate_pairs: tuple[tuple[str, str], ...],
) -> tuple[AllocationComponent, ...]:
    neighbors: dict[str, set[str]] = defaultdict(set)
    for evidence_id, requirement_id in candidate_pairs:
        evidence_vertex = f"e:{evidence_id}"
        requirement_vertex = f"r:{requirement_id}"
        neighbors[evidence_vertex].add(requirement_vertex)
        neighbors[requirement_vertex].add(evidence_vertex)

    for demand in demands:
        neighbors.setdefault(f"r:{demand.requirement_id}", set())

    visited: set[str] = set()
    components: list[AllocationComponent] = []
    for start in sorted(neighbors):
        if start in visited:
            continue
        queue = deque([start])
        visited.add(start)
        vertices: set[str] = set()
        while queue:
            vertex = queue.popleft()
            vertices.add(vertex)
            for neighbor in sorted(neighbors[vertex]):
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)
        requirement_ids = tuple(sorted(v[2:] for v in vertices if v.startswith("r:")))
        evidence_ids = tuple(sorted(v[2:] for v in vertices if v.startswith("e:")))
        edge_count = sum(
            1
            for evidence_id, requirement_id in candidate_pairs
            if evidence_id in evidence_ids and requirement_id in requirement_ids
        )
        components.append(
            AllocationComponent(
                component_id=f"component:{len(components) + 1}",
                requirement_ids=requirement_ids,
                evidence_ids=evidence_ids,
                edge_count=edge_count,
            )
        )
    return tuple(components)


def build_allocation_problem(
    program: RequirementProgramVersion,
    graph: EligibilityGraph,
) -> AllocationProblem:
    nodes = list(_walk(program.root))
    exclusive_nodes = [node for node in nodes if _exclusive_leaf(node)]
    edges_by_requirement: dict[str, list] = defaultdict(list)
    for edge in graph.edges:
        edges_by_requirement[edge.requirement_id].append(edge)

    demands: list[LeafDemand] = []
    candidate_pairs: list[tuple[str, str]] = []
    flexibility: dict[str, int] = defaultdict(int)
    estimated_states = 1

    for node in exclusive_nodes:
        demand, distinct_by = _demand(node)
        eligible = sorted(
            edge.evidence_id
            for edge in edges_by_requirement[node.node_id]
            if edge.state == EligibilityState.ELIGIBLE
        )
        unknown = sorted(
            edge.evidence_id
            for edge in edges_by_requirement[node.node_id]
            if edge.state == EligibilityState.UNKNOWN
        )
        if demand == 0:
            eligible = []
            unknown = []
        demands.append(
            LeafDemand(
                requirement_id=node.node_id,
                demand=demand,
                distinct_by=distinct_by,
                candidate_evidence_ids=tuple(eligible),
                unknown_evidence_ids=tuple(unknown),
            )
        )
        for evidence_id in eligible:
            candidate_pairs.append((evidence_id, node.node_id))
            flexibility[evidence_id] += 1

    candidate_requirements_by_evidence: dict[str, set[str]] = defaultdict(set)
    for evidence_id, requirement_id in candidate_pairs:
        candidate_requirements_by_evidence[evidence_id].add(requirement_id)
    for evidence_id in sorted(candidate_requirements_by_evidence):
        estimated_states *= len(candidate_requirements_by_evidence[evidence_id]) + 1
        if estimated_states > 10**18:
            estimated_states = 10**18
            break

    components = _build_components(tuple(demands), tuple(candidate_pairs))
    evidence_by_id = {item.canonical_id: item for item in graph.evidence}
    matching_compatible = (
        bool(demands)
        and _all_of_only(program.root)
        and all(demand.demand == 1 for demand in demands)
        and all(not demand.unknown_evidence_ids for demand in demands)
        and all(
            evidence_by_id[evidence_id].status.value == "completed"
            for demand in demands
            for evidence_id in demand.candidate_evidence_ids
        )
    )
    if not demands:
        topology = AllocationTopology.DIRECT
    elif matching_compatible:
        topology = AllocationTopology.BIPARTITE_MATCHING
    else:
        topology = AllocationTopology.GENERAL

    payload = {
        "program": program,
        "eligibility_graph": graph,
        "leaf_demands": demands,
        "components": components,
        "topology": topology,
    }
    return AllocationProblem(
        program=program,
        eligibility_graph=graph,
        leaf_demands=tuple(demands),
        exclusive_requirement_ids=tuple(sorted(node.node_id for node in exclusive_nodes)),
        evidence_flexibility=dict(sorted(flexibility.items())),
        components=components,
        topology=topology,
        estimated_state_count=max(1, estimated_states),
        semantic_fingerprint=semantic_fingerprint(payload),
    )


def assignment_keys(assignments: Iterable[Assignment]) -> frozenset[tuple[str, str]]:
    return frozenset(item.key for item in assignments)


def canonical_assignment_key(assignments: Iterable[Assignment]) -> tuple[str, ...]:
    return tuple(
        f"{assignment.requirement_id}<-{assignment.evidence_id}"
        for assignment in sorted(
            assignments,
            key=lambda item: (item.requirement_id, item.evidence_id),
        )
    )


def objective_vector(
    problem: AllocationProblem,
    outcome: RequirementOutcome,
    assignments: Iterable[Assignment],
    profile: ObjectiveProfile | None = None,
) -> ObjectiveVector:
    profile = profile or ObjectiveProfile()
    assignment_tuple = tuple(assignments)
    all_outcomes = tuple(iter_outcomes(outcome))
    completed = sum(item.status == OutcomeStatus.SATISFIED for item in all_outcomes)
    provisional = sum(
        item.status == OutcomeStatus.PROVISIONALLY_SATISFIED for item in all_outcomes
    )
    indeterminate = sum(item.status == OutcomeStatus.INDETERMINATE for item in all_outcomes)
    progress = completed * 4 + provisional * 3 + indeterminate
    flexibility_cost = sum(
        max(0, problem.evidence_flexibility.get(item.evidence_id, 1) - 1)
        for item in assignment_tuple
    )
    return ObjectiveVector(
        root_status_rank=status_rank(outcome.status),
        progress_score=progress,
        completed_satisfied_nodes=completed if profile.prefer_completed else 0,
        provisional_satisfied_nodes=provisional,
        scarcity_preservation=(
            -flexibility_cost if profile.preserve_flexible_evidence else 0
        ),
        assignment_efficiency=(
            -len(assignment_tuple) if profile.minimize_assignments else 0
        ),
    )


def make_solution(
    problem: AllocationProblem,
    backend: SolverBackendName,
    solve_status: SolveStatus,
    assignments: Iterable[Assignment],
    *,
    is_optimal: bool,
    profile: ObjectiveProfile | None = None,
    trace: Iterable[SolverTraceStep] = (),
) -> AllocationSolution:
    assignment_tuple = tuple(
        sorted(assignments, key=lambda item: (item.requirement_id, item.evidence_id))
    )
    outcome = evaluate_requirement_outcome(
        problem.program.root,
        problem.eligibility_graph,
        assignment_keys(assignment_tuple),
    )
    objective = objective_vector(problem, outcome, assignment_tuple, profile)
    canonical_key = canonical_assignment_key(assignment_tuple)
    payload = {
        "backend": backend,
        "solve_status": solve_status,
        "assignments": assignment_tuple,
        "outcome": outcome,
        "objective": objective,
        "canonical_key": canonical_key,
    }
    return AllocationSolution(
        backend=backend,
        solve_status=solve_status,
        is_optimal=is_optimal,
        assignments=assignment_tuple,
        root_outcome=outcome,
        objective=objective,
        canonical_key=canonical_key,
        trace=tuple(trace),
        semantic_fingerprint=semantic_fingerprint(payload),
    )


def solution_is_better(
    candidate: AllocationSolution,
    incumbent: AllocationSolution | None,
) -> bool:
    if incumbent is None:
        return True
    if candidate.objective.as_tuple() != incumbent.objective.as_tuple():
        return candidate.objective.as_tuple() > incumbent.objective.as_tuple()
    return candidate.canonical_key < incumbent.canonical_key


def solutions_semantically_equivalent(
    left: AllocationSolution,
    right: AllocationSolution,
) -> bool:
    return (
        left.root_outcome.status == right.root_outcome.status
        and left.objective.as_tuple() == right.objective.as_tuple()
    )


def validate_solution(
    problem: AllocationProblem,
    solution: AllocationSolution,
    profile: ObjectiveProfile | None = None,
) -> SolutionValidation:
    diagnostics: list[Diagnostic] = []
    demand_map = problem.demand_map()
    evidence_map = problem.evidence_map()
    eligible_pairs = {
        (edge.evidence_id, edge.requirement_id)
        for edge in problem.eligibility_graph.edges
        if edge.state == EligibilityState.ELIGIBLE
    }
    evidence_use: dict[str, list[str]] = defaultdict(list)
    requirement_use: dict[str, list[str]] = defaultdict(list)

    for assignment in solution.assignments:
        pair = assignment.key
        if assignment.evidence_id not in evidence_map:
            diagnostics.append(
                Diagnostic(
                    code="SOL-E001",
                    severity=Severity.ERROR,
                    message=f"Unknown evidence assignment: {assignment.evidence_id}",
                    entity_refs=(assignment.evidence_id,),
                )
            )
        if assignment.requirement_id not in demand_map:
            diagnostics.append(
                Diagnostic(
                    code="SOL-E002",
                    severity=Severity.ERROR,
                    message=f"Unknown or nonexclusive requirement: {assignment.requirement_id}",
                    entity_refs=(assignment.requirement_id,),
                )
            )
        if pair not in eligible_pairs:
            diagnostics.append(
                Diagnostic(
                    code="SOL-E003",
                    severity=Severity.ERROR,
                    message="Assignment uses an ineligible evidence-to-requirement edge.",
                    entity_refs=(assignment.evidence_id, assignment.requirement_id),
                )
            )
        evidence_use[assignment.evidence_id].append(assignment.requirement_id)
        requirement_use[assignment.requirement_id].append(assignment.evidence_id)

    for evidence_id, requirement_ids in sorted(evidence_use.items()):
        if len(requirement_ids) > 1:
            diagnostics.append(
                Diagnostic(
                    code="SOL-E004",
                    severity=Severity.ERROR,
                    message="Evidence exceeds exclusive allocation capacity one.",
                    entity_refs=(evidence_id, *sorted(requirement_ids)),
                )
            )

    for requirement_id, evidence_ids in sorted(requirement_use.items()):
        demand = demand_map.get(requirement_id)
        if demand is None:
            continue
        if len(evidence_ids) > demand.demand:
            diagnostics.append(
                Diagnostic(
                    code="SOL-E005",
                    severity=Severity.ERROR,
                    message=(
                        f"Requirement received {len(evidence_ids)} assignments but capacity is "
                        f"{demand.demand}."
                    ),
                    entity_refs=(requirement_id, *sorted(evidence_ids)),
                )
            )
        if demand.distinct_by == "course":
            course_ids = [evidence_map[item].course_id for item in evidence_ids if item in evidence_map]
            if len(course_ids) != len(set(course_ids)):
                diagnostics.append(
                    Diagnostic(
                        code="SOL-E006",
                        severity=Severity.ERROR,
                        message="Requirement assigns repeated attempts of the same course despite course distinctness.",
                        entity_refs=(requirement_id, *sorted(evidence_ids)),
                    )
                )

    recomputed_outcome = evaluate_requirement_outcome(
        problem.program.root,
        problem.eligibility_graph,
        assignment_keys(solution.assignments),
    )
    recomputed_objective = objective_vector(
        problem,
        recomputed_outcome,
        solution.assignments,
        profile,
    )
    if recomputed_outcome != solution.root_outcome:
        diagnostics.append(
            Diagnostic(
                code="SOL-E007",
                severity=Severity.ERROR,
                message="Stored requirement outcome does not match independent recomputation.",
            )
        )
    if recomputed_objective != solution.objective:
        diagnostics.append(
            Diagnostic(
                code="SOL-E008",
                severity=Severity.ERROR,
                message="Stored objective vector does not match independent recomputation.",
            )
        )

    return SolutionValidation(
        valid=not any(item.severity == Severity.ERROR for item in diagnostics),
        diagnostics=tuple(diagnostics),
        recomputed_outcome=recomputed_outcome,
        recomputed_objective=recomputed_objective,
    )
