from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable
from enum import StrEnum
from typing import Literal

from pydantic import Field

from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, FrozenModel, Severity
from reqgraph.eligibility import EligibilityGraph, EligibilityState
from reqgraph.exceptions import ExceptionOverlayArtifact, SharingPermissionException
from reqgraph.policies import OverlapMode, OverlapRule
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
    DistinctCountNode,
    GpaMinimumNode,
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
    distinct_by: Literal["course", "attempt", "subject"] = "attempt"
    scope_id: str = "program"
    consumption_dimension: str = "exclusive_slot"
    waived: bool = False
    candidate_evidence_ids: tuple[str, ...] = ()
    unknown_evidence_ids: tuple[str, ...] = ()


class OverlapObservation(FrozenModel):
    rule_id: str
    shared_evidence_ids: tuple[str, ...]
    count: int = Field(ge=0)
    limit: int | None = Field(default=None, ge=0)
    violated: bool = False
    discouraged_penalty: int = Field(default=0, ge=0)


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
    overlap_rules: tuple[OverlapRule, ...] = ()
    sharing_permissions: tuple[SharingPermissionException, ...] = ()
    forced_assignments: tuple["Assignment", ...] = ()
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


AllocationProblem.model_rebuild()


class ObjectiveProfile(FrozenModel):
    schema_version: Literal["objective-profile.v1"] = "objective-profile.v1"
    profile_id: str = "default-allocation"
    version: str = "1"
    prefer_completed: bool = True
    minimize_exception_use: bool = True
    minimize_discouraged_overlap: bool = True
    preserve_flexible_evidence: bool = True
    minimize_assignments: bool = True


class ObjectiveVector(FrozenModel):
    root_status_rank: int
    progress_score: int
    completed_satisfied_nodes: int
    provisional_satisfied_nodes: int
    exception_restraint: int
    overlap_restraint: int
    scarcity_preservation: int
    assignment_efficiency: int

    def as_tuple(self) -> tuple[int, ...]:
        return (
            self.root_status_rank,
            self.progress_score,
            self.completed_satisfied_nodes,
            self.provisional_satisfied_nodes,
            self.exception_restraint,
            self.overlap_restraint,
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
    return (
        getattr(node, "children", None) is None
        and not isinstance(node, (CreditMinimumNode, GpaMinimumNode, DistinctCountNode))
    )


def _demand(node: RequirementNode) -> tuple[int, Literal["course", "attempt", "subject"]]:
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


def _canonical_evidence_id(graph: EligibilityGraph, raw_evidence_id: str) -> str | None:
    for item in graph.evidence:
        if raw_evidence_id == item.canonical_id or raw_evidence_id in item.selected_attempt_ids:
            return item.canonical_id
    return None


def build_allocation_problem(
    program: RequirementProgramVersion,
    graph: EligibilityGraph,
    exception_overlay: ExceptionOverlayArtifact | None = None,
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
    waived_ids = set(graph.waived_requirement_ids)

    for node in exclusive_nodes:
        demand, distinct_by = _demand(node)
        waived = node.node_id in waived_ids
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
        if demand == 0 or waived:
            eligible = []
            unknown = []
            demand = 0
        demands.append(
            LeafDemand(
                requirement_id=node.node_id,
                demand=demand,
                distinct_by=distinct_by,
                scope_id=node.scope_id,
                consumption_dimension=node.consumption_dimension,
                waived=waived,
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
    demand_by_id = {item.requirement_id: item for item in demands}
    for evidence_id in sorted(candidate_requirements_by_evidence):
        grouped_resources: dict[tuple[str, str], int] = defaultdict(int)
        for requirement_id in candidate_requirements_by_evidence[evidence_id]:
            demand = demand_by_id[requirement_id]
            grouped_resources[(demand.scope_id, demand.consumption_dimension)] += 1
        evidence_states = 1
        for candidate_count in grouped_resources.values():
            # Capacity is one inside each scope/dimension, so each resource group
            # contributes "unassigned or one of N requirements" choices.
            evidence_states *= candidate_count + 1
        estimated_states *= evidence_states
        if estimated_states > 10**18:
            estimated_states = 10**18
            break

    components = _build_components(tuple(demands), tuple(candidate_pairs))
    evidence_by_id = {item.canonical_id: item for item in graph.evidence}
    overlap_rules = tuple(
        rule
        for rule in graph.effective_policy.overlap_rules
        if rule.effective_interval.contains(graph.temporal_context.as_of)
    )
    sharing_permissions = (
        exception_overlay.sharing_permissions if exception_overlay is not None else ()
    )
    forced_assignments: list[Assignment] = []
    if exception_overlay is not None:
        for forced in exception_overlay.forced_assignments:
            canonical_id = _canonical_evidence_id(graph, forced.evidence_id)
            if canonical_id is not None:
                forced_assignments.append(
                    Assignment(
                        evidence_id=canonical_id,
                        requirement_id=forced.target_requirement_id,
                    )
                )

    active_demands = [item for item in demands if item.demand > 0]
    scope_dimensions = {
        (item.scope_id, item.consumption_dimension) for item in active_demands
    }
    matching_compatible = (
        bool(active_demands)
        and _all_of_only(program.root)
        and all(demand.demand == 1 for demand in active_demands)
        and all(not demand.unknown_evidence_ids for demand in active_demands)
        and len(scope_dimensions) == 1
        and not overlap_rules
        and not sharing_permissions
        and not forced_assignments
        and not any(edge.exception_refs for edge in graph.edges)
        and all(
            evidence_by_id[evidence_id].status.value == "completed"
            for demand in active_demands
            for evidence_id in demand.candidate_evidence_ids
        )
    )
    if not active_demands:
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
        "overlap_rules": overlap_rules,
        "sharing_permissions": sharing_permissions,
        "forced_assignments": forced_assignments,
        "topology": topology,
    }
    return AllocationProblem(
        program=program,
        eligibility_graph=graph,
        leaf_demands=tuple(demands),
        exclusive_requirement_ids=tuple(sorted(node.node_id for node in exclusive_nodes)),
        evidence_flexibility=dict(sorted(flexibility.items())),
        components=components,
        overlap_rules=overlap_rules,
        sharing_permissions=sharing_permissions,
        forced_assignments=tuple(
            sorted(forced_assignments, key=lambda item: (item.requirement_id, item.evidence_id))
        ),
        topology=topology,
        estimated_state_count=max(1, estimated_states),
        semantic_fingerprint=semantic_fingerprint(payload),
    )


def assignment_resource_key(problem: AllocationProblem, assignment: Assignment) -> tuple[str, str, str]:
    demand = problem.demand_map()[assignment.requirement_id]
    return assignment.evidence_id, demand.scope_id, demand.consumption_dimension


def _permission_matches(
    permission: SharingPermissionException,
    evidence_id: str,
    problem: AllocationProblem,
    left_scope: str,
    right_scope: str,
) -> bool:
    item = problem.evidence_map().get(evidence_id)
    if item is None:
        return False
    permission_pair = tuple(sorted((permission.left_scope_id, permission.right_scope_id)))
    requested_pair = tuple(sorted((left_scope, right_scope)))
    if permission_pair != requested_pair:
        return False
    return (
        permission.evidence_id in {evidence_id, *item.selected_attempt_ids}
        if permission.evidence_id is not None
        else permission.course_id == item.course_id
        if permission.course_id is not None
        else True
    )


def overlap_observations(
    problem: AllocationProblem,
    assignments: Iterable[Assignment],
) -> tuple[OverlapObservation, ...]:
    assignment_tuple = tuple(assignments)
    demand_map = problem.demand_map()
    by_scope: dict[tuple[str, str], set[str]] = defaultdict(set)
    for assignment in assignment_tuple:
        demand = demand_map.get(assignment.requirement_id)
        if demand is None:
            continue
        by_scope[(demand.scope_id, demand.consumption_dimension)].add(assignment.evidence_id)

    observations: list[OverlapObservation] = []
    for rule in problem.overlap_rules:
        left = by_scope[(rule.left_scope_id, rule.consumption_dimension)]
        right = by_scope[(rule.right_scope_id, rule.consumption_dimension)]
        shared = sorted(left & right)
        exempt_capacity = sum(
            permission.additional_shared_uses
            for permission in problem.sharing_permissions
            for evidence_id in shared
            if _permission_matches(
                permission,
                evidence_id,
                problem,
                rule.left_scope_id,
                rule.right_scope_id,
            )
        )
        if rule.mode == OverlapMode.ALLOWED:
            limit = None
            violated = False
            penalty = 0
        elif rule.mode == OverlapMode.DISCOURAGED:
            limit = None
            violated = False
            penalty = len(shared) * rule.penalty_per_shared
        else:
            base_limit = 0 if rule.mode == OverlapMode.PROHIBITED else rule.max_shared
            limit = base_limit + exempt_capacity
            violated = len(shared) > limit
            penalty = 0
        observations.append(
            OverlapObservation(
                rule_id=rule.rule_id,
                shared_evidence_ids=tuple(shared),
                count=len(shared),
                limit=limit,
                violated=violated,
                discouraged_penalty=penalty,
            )
        )
    return tuple(observations)


def assignments_satisfy_hard_constraints(
    problem: AllocationProblem,
    assignments: Iterable[Assignment],
) -> bool:
    assignment_tuple = tuple(assignments)
    demand_map = problem.demand_map()
    evidence_map = problem.evidence_map()
    eligible_pairs = {
        (edge.evidence_id, edge.requirement_id)
        for edge in problem.eligibility_graph.edges
        if edge.state == EligibilityState.ELIGIBLE
    }
    resource_keys: set[tuple[str, str, str]] = set()
    requirement_use: dict[str, list[str]] = defaultdict(list)
    for assignment in assignment_tuple:
        if assignment.key not in eligible_pairs:
            return False
        demand = demand_map.get(assignment.requirement_id)
        if demand is None:
            return False
        resource_key = assignment_resource_key(problem, assignment)
        if resource_key in resource_keys:
            return False
        resource_keys.add(resource_key)
        requirement_use[assignment.requirement_id].append(assignment.evidence_id)
    for requirement_id, evidence_ids in requirement_use.items():
        demand = demand_map[requirement_id]
        if len(evidence_ids) > demand.demand:
            return False
        if demand.distinct_by in {"course", "subject"}:
            values = []
            for evidence_id in evidence_ids:
                item = evidence_map[evidence_id]
                values.append(
                    item.course_id
                    if demand.distinct_by == "course"
                    else _subject_for(problem, item.course_id)
                )
            if len(values) != len(set(values)):
                return False
    assignment_set = {item.key for item in assignment_tuple}
    if not {item.key for item in problem.forced_assignments}.issubset(assignment_set):
        return False
    return not any(item.violated for item in overlap_observations(problem, assignment_tuple))


def _subject_for(problem: AllocationProblem, course_id: str) -> str:
    course = problem.program.course_map().get(course_id)
    if course is not None and course.subject:
        return course.subject
    return course_id.split(":")[-2] if ":" in course_id else course_id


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
    progress = sum(
        (
            4 if item.status == OutcomeStatus.SATISFIED
            else 3 if item.status == OutcomeStatus.PROVISIONALLY_SATISFIED
            else 1 if item.status == OutcomeStatus.INDETERMINATE
            else 0
        )
        * max(1, _node_weight(problem.program.root, item.requirement_id))
        for item in all_outcomes
    )
    flexibility_cost = sum(
        max(0, problem.evidence_flexibility.get(item.evidence_id, 1) - 1)
        for item in assignment_tuple
    )
    selected_pairs = {item.key for item in assignment_tuple}
    exception_refs = {
        ref
        for edge in problem.eligibility_graph.edges
        if (edge.evidence_id, edge.requirement_id) in selected_pairs
        for ref in edge.exception_refs
    }
    exception_refs.update(
        ref for item in all_outcomes for ref in item.applied_exception_refs
    )
    overlap_penalty = sum(
        item.discouraged_penalty
        for item in overlap_observations(problem, assignment_tuple)
    )
    return ObjectiveVector(
        root_status_rank=status_rank(outcome.status),
        progress_score=progress,
        completed_satisfied_nodes=completed if profile.prefer_completed else 0,
        provisional_satisfied_nodes=provisional,
        exception_restraint=(-len(exception_refs) if profile.minimize_exception_use else 0),
        overlap_restraint=(-overlap_penalty if profile.minimize_discouraged_overlap else 0),
        scarcity_preservation=(
            -flexibility_cost if profile.preserve_flexible_evidence else 0
        ),
        assignment_efficiency=(
            -len(assignment_tuple) if profile.minimize_assignments else 0
        ),
    )


def _node_weight(root: RequirementNode, requirement_id: str) -> int:
    for node in _walk(root):
        if node.node_id == requirement_id:
            return node.priority_weight
    return 1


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
    resource_use: dict[tuple[str, str, str], list[str]] = defaultdict(list)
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
            continue
        if pair not in eligible_pairs:
            diagnostics.append(
                Diagnostic(
                    code="SOL-E003",
                    severity=Severity.ERROR,
                    message="Assignment uses an ineligible evidence-to-requirement edge.",
                    entity_refs=(assignment.evidence_id, assignment.requirement_id),
                )
            )
        resource_use[assignment_resource_key(problem, assignment)].append(
            assignment.requirement_id
        )
        requirement_use[assignment.requirement_id].append(assignment.evidence_id)

    for resource_key, requirement_ids in sorted(resource_use.items()):
        if len(requirement_ids) > 1:
            evidence_id, scope_id, dimension = resource_key
            diagnostics.append(
                Diagnostic(
                    code="SOL-E004",
                    severity=Severity.ERROR,
                    message=(
                        "Evidence exceeds capacity one within the same scope and "
                        "consumption dimension."
                    ),
                    entity_refs=(evidence_id, scope_id, dimension, *sorted(requirement_ids)),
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
        if demand.distinct_by in {"course", "subject"}:
            values = []
            for evidence_id in evidence_ids:
                if evidence_id not in evidence_map:
                    continue
                course_id = evidence_map[evidence_id].course_id
                values.append(
                    course_id
                    if demand.distinct_by == "course"
                    else _subject_for(problem, course_id)
                )
            if len(values) != len(set(values)):
                diagnostics.append(
                    Diagnostic(
                        code="SOL-E006",
                        severity=Severity.ERROR,
                        message=(
                            "Requirement assigns duplicate values despite its distinctness "
                            "contract."
                        ),
                        entity_refs=(requirement_id, *sorted(evidence_ids)),
                        details={"distinct_by": demand.distinct_by},
                    )
                )

    assignment_set = {item.key for item in solution.assignments}
    missing_forced = sorted(
        item.key for item in problem.forced_assignments if item.key not in assignment_set
    )
    if missing_forced:
        diagnostics.append(
            Diagnostic(
                code="SOL-E009",
                severity=Severity.ERROR,
                message="Solution omits one or more forced assignments.",
                details={"missing_forced_assignments": missing_forced},
            )
        )

    for observation in overlap_observations(problem, solution.assignments):
        if observation.violated:
            diagnostics.append(
                Diagnostic(
                    code="SOL-E010",
                    severity=Severity.ERROR,
                    message="Solution violates a cross-scope overlap rule.",
                    entity_refs=(observation.rule_id, *observation.shared_evidence_ids),
                    details={
                        "count": observation.count,
                        "limit": observation.limit,
                    },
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

