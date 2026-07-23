from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter

from reqgraph.allocation import (
    AllocationProblem,
    AllocationTopology,
    Assignment,
    ObjectiveProfile,
    SolutionSet,
    SolveLimits,
    SolveStatus,
    SolverBackendName,
    SolverStats,
    SolverTraceStep,
    SupportAssessment,
    make_solution,
)
from reqgraph.common import Diagnostic, Severity


@dataclass
class _Edge:
    to: int
    rev: int
    capacity: int
    cost: int
    label: tuple[str, str] | None = None


def _add_edge(
    graph: list[list[_Edge]],
    source: int,
    target: int,
    capacity: int,
    cost: int,
    label: tuple[str, str] | None = None,
) -> None:
    forward = _Edge(target, len(graph[target]), capacity, cost, label)
    reverse = _Edge(source, len(graph[source]), 0, -cost, label)
    graph[source].append(forward)
    graph[target].append(reverse)


class MatchingBackend:
    name = SolverBackendName.MATCHING

    def supports(self, problem: AllocationProblem) -> SupportAssessment:
        reasons: list[str] = []
        if problem.topology != AllocationTopology.BIPARTITE_MATCHING:
            reasons.append(
                "Program is not an all-of composition of completed, unit-demand exclusive leaves."
            )
        if any(item.demand != 1 for item in problem.leaf_demands):
            reasons.append("Matching v1 supports demand one only.")
        if any(item.unknown_evidence_ids for item in problem.leaf_demands):
            reasons.append(
                "Matching v1 declines unknown eligibility because it cannot preserve "
                "indeterminate audit semantics."
            )
        return SupportAssessment(
            supported=not reasons,
            backend=self.name,
            reasons=tuple(reasons),
            capability_region=(
                "Minimum-cost maximum bipartite matching for all-of programs with completed "
                "evidence and unit-demand exclusive leaves."
            ),
        )

    def solve(
        self,
        problem: AllocationProblem,
        objective: ObjectiveProfile,
        limits: SolveLimits,
    ) -> SolutionSet:
        del limits
        support = self.supports(problem)
        if not support.supported:
            return SolutionSet(
                backend=self.name,
                solve_status=SolveStatus.UNSUPPORTED,
                support=support,
                diagnostics=(
                    Diagnostic(
                        code="MAT-E001",
                        severity=Severity.ERROR,
                        message="Matching backend does not support this problem topology.",
                        details={"reasons": list(support.reasons)},
                    ),
                ),
            )

        started = perf_counter()
        evidence_ids = sorted(
            {
                evidence_id
                for demand in problem.leaf_demands
                for evidence_id in demand.candidate_evidence_ids
            }
        )
        requirement_ids = sorted(item.requirement_id for item in problem.leaf_demands)
        source = 0
        evidence_offset = 1
        requirement_offset = evidence_offset + len(evidence_ids)
        sink = requirement_offset + len(requirement_ids)
        graph: list[list[_Edge]] = [[] for _ in range(sink + 1)]
        evidence_index = {
            evidence_id: evidence_offset + index
            for index, evidence_id in enumerate(evidence_ids)
        }
        requirement_index = {
            requirement_id: requirement_offset + index
            for index, requirement_id in enumerate(requirement_ids)
        }

        for evidence_id in evidence_ids:
            _add_edge(graph, source, evidence_index[evidence_id], 1, 0)
        for requirement_id in requirement_ids:
            _add_edge(graph, requirement_index[requirement_id], sink, 1, 0)

        ordered_pairs = sorted(
            (
                demand.requirement_id,
                evidence_id,
            )
            for demand in problem.leaf_demands
            for evidence_id in demand.candidate_evidence_ids
        )
        edge_count = len(ordered_pairs)
        # Maximum-cardinality flow is the primary objective. Edge cost then encodes
        # the semantic scarcity objective followed by the exact canonical tuple
        # tie-break used by ``solution_is_better``. For equal-cardinality sets,
        # maximizing the binary selection vector in canonical edge order is
        # equivalent to choosing the lexicographically smallest sorted assignment
        # tuple. Python's arbitrary-precision integers keep this exact.
        maximum_binary_reward = (1 << edge_count) - 1 if edge_count else 0
        maximum_assignments = min(len(evidence_ids), len(requirement_ids))
        flexibility_scale = maximum_assignments * maximum_binary_reward + 1
        pair_costs: dict[tuple[str, str], int] = {}
        for rank, (requirement_id, evidence_id) in enumerate(ordered_pairs):
            flexibility_cost = (
                max(
                    0,
                    problem.evidence_flexibility.get(evidence_id, 1) - 1,
                )
                if objective.preserve_flexible_evidence
                else 0
            )
            canonical_reward = 1 << (edge_count - rank - 1)
            canonical_penalty = maximum_binary_reward - canonical_reward
            pair_costs[(evidence_id, requirement_id)] = (
                flexibility_cost * flexibility_scale + canonical_penalty
            )

        for demand in sorted(problem.leaf_demands, key=lambda item: item.requirement_id):
            for evidence_id in sorted(demand.candidate_evidence_ids):
                _add_edge(
                    graph,
                    evidence_index[evidence_id],
                    requirement_index[demand.requirement_id],
                    1,
                    pair_costs[(evidence_id, demand.requirement_id)],
                    (evidence_id, demand.requirement_id),
                )

        total_flow = 0
        total_cost = 0
        trace: list[SolverTraceStep] = []
        vertex_count = len(graph)
        while True:
            distance = [10**18] * vertex_count
            previous_vertex = [-1] * vertex_count
            previous_edge = [-1] * vertex_count
            distance[source] = 0

            for _ in range(vertex_count - 1):
                changed = False
                for vertex in range(vertex_count):
                    if distance[vertex] == 10**18:
                        continue
                    for edge_index, edge in enumerate(graph[vertex]):
                        if edge.capacity <= 0:
                            continue
                        candidate = distance[vertex] + edge.cost
                        if candidate < distance[edge.to]:
                            distance[edge.to] = candidate
                            previous_vertex[edge.to] = vertex
                            previous_edge[edge.to] = edge_index
                            changed = True
                if not changed:
                    break

            if previous_vertex[sink] == -1:
                break

            vertex = sink
            path_actions: list[tuple[str, str, str]] = []
            while vertex != source:
                parent = previous_vertex[vertex]
                edge_index = previous_edge[vertex]
                edge = graph[parent][edge_index]
                if edge.label is not None:
                    action = "assign" if edge.cost >= 0 else "release"
                    path_actions.append((action, edge.label[0], edge.label[1]))
                edge.capacity -= 1
                graph[vertex][edge.rev].capacity += 1
                vertex = parent
            total_flow += 1
            total_cost += distance[sink]
            for action, evidence_id, requirement_id in reversed(path_actions):
                trace.append(
                    SolverTraceStep(
                        sequence=len(trace) + 1,
                        code=(
                            "MATCH_AUGMENT_ASSIGN"
                            if action == "assign"
                            else "MATCH_AUGMENT_RELEASE"
                        ),
                        message=(
                            "Augmenting path assigned this candidate."
                            if action == "assign"
                            else "Augmenting path released this earlier assignment before reassignment."
                        ),
                        evidence_id=evidence_id,
                        requirement_id=requirement_id,
                        details={"flow": total_flow},
                    )
                )

        assignments: list[Assignment] = []
        for evidence_id in evidence_ids:
            vertex = evidence_index[evidence_id]
            for edge in graph[vertex]:
                if edge.label is None:
                    continue
                # A forward assignment edge with capacity zero carries one unit of flow.
                if edge.capacity == 0:
                    assignments.append(
                        Assignment(
                            evidence_id=edge.label[0],
                            requirement_id=edge.label[1],
                        )
                    )

        solution = make_solution(
            problem,
            self.name,
            SolveStatus.OPTIMAL,
            assignments,
            is_optimal=True,
            profile=objective,
            trace=trace,
        )
        selected_flexibility_cost = sum(
            max(0, problem.evidence_flexibility.get(item.evidence_id, 1) - 1)
            for item in assignments
        )
        elapsed = (perf_counter() - started) * 1000
        return SolutionSet(
            backend=self.name,
            solve_status=SolveStatus.OPTIMAL,
            support=support,
            primary=solution,
            stats=SolverStats(
                states_explored=total_flow,
                candidate_edges=sum(len(item.candidate_evidence_ids) for item in problem.leaf_demands),
                assignments_selected=len(assignments),
                components=len(problem.components),
                wall_time_ms=elapsed,
                backend_details={
                    "flow": total_flow,
                    "encoded_cost": str(total_cost),
                    "flexibility_cost": selected_flexibility_cost,
                },
            ),
        )
