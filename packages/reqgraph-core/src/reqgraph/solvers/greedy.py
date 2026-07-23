from __future__ import annotations

from collections import defaultdict
from time import perf_counter

from reqgraph.allocation import (
    AllocationProblem,
    Assignment,
    ObjectiveProfile,
    SolutionSet,
    SolveLimits,
    SolveStatus,
    SolverBackendName,
    SolverStats,
    SolverTraceStep,
    SupportAssessment,
    assignment_resource_key,
    make_solution,
    overlap_observations,
)


class GreedyBackend:
    name = SolverBackendName.GREEDY

    def supports(self, problem: AllocationProblem) -> SupportAssessment:
        return SupportAssessment(
            supported=True,
            backend=self.name,
            capability_region=(
                "Deterministic first-fit baseline for every finite allocation problem; "
                "supports scope-local capacity but remains intentionally non-authoritative."
            ),
        )

    def solve(
        self,
        problem: AllocationProblem,
        objective: ObjectiveProfile,
        limits: SolveLimits,
    ) -> SolutionSet:
        del limits
        started = perf_counter()
        evidence_map = problem.evidence_map()
        used_resources: set[tuple[str, str, str]] = set()
        assignments: list[Assignment] = []
        trace: list[SolverTraceStep] = []
        requirement_assignments: dict[str, list[str]] = defaultdict(list)
        sequence = 0

        def distinct_value(evidence_id: str, requirement_id: str) -> str:
            demand = problem.demand_map()[requirement_id]
            item = evidence_map[evidence_id]
            if demand.distinct_by == "course":
                return item.course_id
            if demand.distinct_by == "subject":
                course = problem.program.course_map().get(item.course_id)
                if course is not None and course.subject:
                    return course.subject
                return item.course_id.split(":")[-2] if ":" in item.course_id else item.course_id
            return evidence_id

        def try_add(assignment: Assignment, code: str, message: str) -> bool:
            nonlocal sequence
            demand = problem.demand_map().get(assignment.requirement_id)
            if demand is None:
                return False
            resource_key = assignment_resource_key(problem, assignment)
            if resource_key in used_resources:
                sequence += 1
                trace.append(
                    SolverTraceStep(
                        sequence=sequence,
                        code="GREEDY_SKIP_USED_RESOURCE",
                        message=(
                            "Candidate is already consumed in the same scope and "
                            "consumption dimension."
                        ),
                        evidence_id=assignment.evidence_id,
                        requirement_id=assignment.requirement_id,
                        details={"scope_id": demand.scope_id, "dimension": demand.consumption_dimension},
                    )
                )
                return False
            current = requirement_assignments[assignment.requirement_id]
            if len(current) >= demand.demand:
                return False
            value = distinct_value(assignment.evidence_id, assignment.requirement_id)
            if demand.distinct_by in {"course", "subject"} and any(
                distinct_value(item, assignment.requirement_id) == value for item in current
            ):
                sequence += 1
                trace.append(
                    SolverTraceStep(
                        sequence=sequence,
                        code="GREEDY_SKIP_REPEAT",
                        message="Candidate duplicates a value already selected for the requirement.",
                        evidence_id=assignment.evidence_id,
                        requirement_id=assignment.requirement_id,
                        details={"distinct_by": demand.distinct_by},
                    )
                )
                return False
            assignments.append(assignment)
            used_resources.add(resource_key)
            requirement_assignments[assignment.requirement_id].append(assignment.evidence_id)
            if any(item.violated for item in overlap_observations(problem, assignments)):
                assignments.pop()
                used_resources.remove(resource_key)
                requirement_assignments[assignment.requirement_id].pop()
                sequence += 1
                trace.append(
                    SolverTraceStep(
                        sequence=sequence,
                        code="GREEDY_SKIP_OVERLAP",
                        message="Candidate would violate a cross-scope overlap rule.",
                        evidence_id=assignment.evidence_id,
                        requirement_id=assignment.requirement_id,
                    )
                )
                return False
            sequence += 1
            trace.append(
                SolverTraceStep(
                    sequence=sequence,
                    code=code,
                    message=message,
                    evidence_id=assignment.evidence_id,
                    requirement_id=assignment.requirement_id,
                )
            )
            return True

        for assignment in problem.forced_assignments:
            try_add(
                assignment,
                "GREEDY_FORCE_ASSIGN",
                "Applied an authorized forced assignment before first-fit allocation.",
            )

        for demand in problem.leaf_demands:
            selected = len(requirement_assignments[demand.requirement_id])
            for evidence_id in sorted(demand.candidate_evidence_ids):
                if selected >= demand.demand:
                    break
                if (evidence_id, demand.requirement_id) in {
                    item.key for item in problem.forced_assignments
                }:
                    continue
                if try_add(
                    Assignment(
                        evidence_id=evidence_id,
                        requirement_id=demand.requirement_id,
                    ),
                    "GREEDY_ASSIGN",
                    "Selected the first currently available eligible candidate.",
                ):
                    selected += 1
            if selected < demand.demand:
                sequence += 1
                trace.append(
                    SolverTraceStep(
                        sequence=sequence,
                        code="GREEDY_UNFILLED",
                        message="The requirement remained below demand after first-fit selection.",
                        requirement_id=demand.requirement_id,
                        details={"selected": selected, "demand": demand.demand},
                    )
                )

        solution = make_solution(
            problem,
            self.name,
            SolveStatus.FEASIBLE,
            assignments,
            is_optimal=False,
            profile=objective,
            trace=trace,
        )
        return SolutionSet(
            backend=self.name,
            solve_status=SolveStatus.FEASIBLE,
            support=self.supports(problem),
            primary=solution,
            stats=SolverStats(
                candidate_edges=sum(
                    len(item.candidate_evidence_ids) for item in problem.leaf_demands
                ),
                assignments_selected=len(assignments),
                components=len(problem.components),
                wall_time_ms=(perf_counter() - started) * 1000,
            ),
        )
