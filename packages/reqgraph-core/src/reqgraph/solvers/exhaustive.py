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
    SupportAssessment,
    make_solution,
    solution_is_better,
)
from reqgraph.common import Diagnostic, Severity


class ExhaustiveBackend:
    name = SolverBackendName.EXHAUSTIVE

    def supports(self, problem: AllocationProblem) -> SupportAssessment:
        return SupportAssessment(
            supported=True,
            backend=self.name,
            capability_region=(
                "Exact enumeration of finite exclusive assignments; intended for bounded cases "
                "and correctness-oracle use."
            ),
        )

    def solve(
        self,
        problem: AllocationProblem,
        objective: ObjectiveProfile,
        limits: SolveLimits,
    ) -> SolutionSet:
        started = perf_counter()
        demand_map = problem.demand_map()
        evidence_map = problem.evidence_map()
        candidate_requirements: dict[str, list[str]] = defaultdict(list)
        for demand in problem.leaf_demands:
            for evidence_id in demand.candidate_evidence_ids:
                candidate_requirements[evidence_id].append(demand.requirement_id)

        evidence_order = sorted(
            candidate_requirements,
            key=lambda evidence_id: (
                -len(candidate_requirements[evidence_id]),
                evidence_id,
            ),
        )
        requirement_assignments: dict[str, list[str]] = defaultdict(list)
        selected: list[Assignment] = []
        best = None
        equal_best: dict[tuple[str, ...], object] = {}
        states_explored = 0
        limit_reached = False

        def can_assign(evidence_id: str, requirement_id: str) -> bool:
            demand = demand_map[requirement_id]
            current = requirement_assignments[requirement_id]
            if len(current) >= demand.demand:
                return False
            if demand.distinct_by == "course":
                course_id = evidence_map[evidence_id].course_id
                if any(evidence_map[item].course_id == course_id for item in current):
                    return False
            return True

        def consider() -> None:
            nonlocal best
            solution = make_solution(
                problem,
                self.name,
                SolveStatus.OPTIMAL,
                selected,
                is_optimal=True,
                profile=objective,
            )
            if solution_is_better(solution, best):
                best = solution
                equal_best.clear()
                equal_best[solution.canonical_key] = solution
            elif (
                best is not None
                and solution.objective.as_tuple() == best.objective.as_tuple()
            ):
                equal_best.setdefault(solution.canonical_key, solution)

        def search(index: int) -> None:
            nonlocal states_explored, limit_reached
            if limit_reached:
                return
            states_explored += 1
            if states_explored > limits.max_states:
                limit_reached = True
                return
            if (perf_counter() - started) > limits.time_limit_seconds:
                limit_reached = True
                return
            if index == len(evidence_order):
                consider()
                return

            evidence_id = evidence_order[index]
            search(index + 1)
            for requirement_id in sorted(candidate_requirements[evidence_id]):
                if not can_assign(evidence_id, requirement_id):
                    continue
                assignment = Assignment(
                    evidence_id=evidence_id,
                    requirement_id=requirement_id,
                )
                selected.append(assignment)
                requirement_assignments[requirement_id].append(evidence_id)
                search(index + 1)
                requirement_assignments[requirement_id].pop()
                selected.pop()
                if limit_reached:
                    return

        search(0)
        elapsed = (perf_counter() - started) * 1000
        status = SolveStatus.LIMIT_REACHED if limit_reached else SolveStatus.OPTIMAL
        diagnostics: list[Diagnostic] = []
        if limit_reached:
            diagnostics.append(
                Diagnostic(
                    code="SOL-W001",
                    severity=Severity.WARNING,
                    message=(
                        "Exhaustive enumeration reached its configured state or time limit; "
                        "the incumbent is feasible but not proven optimal."
                    ),
                    details={
                        "states_explored": states_explored,
                        "max_states": limits.max_states,
                        "time_limit_seconds": limits.time_limit_seconds,
                    },
                )
            )
        if best is not None and limit_reached:
            best = best.model_copy(
                update={"solve_status": status, "is_optimal": False}
            )
        alternatives = tuple(
            solution
            for key, solution in sorted(equal_best.items())
            if best is not None and key != best.canonical_key
        )[: limits.max_solutions - 1]
        return SolutionSet(
            backend=self.name,
            solve_status=status,
            support=self.supports(problem),
            primary=best,
            alternatives=alternatives,
            diagnostics=tuple(diagnostics),
            stats=SolverStats(
                states_explored=states_explored,
                candidate_edges=sum(len(item.candidate_evidence_ids) for item in problem.leaf_demands),
                assignments_selected=len(best.assignments) if best else 0,
                components=len(problem.components),
                wall_time_ms=elapsed,
                backend_details={"estimated_state_count": problem.estimated_state_count},
            ),
        )
