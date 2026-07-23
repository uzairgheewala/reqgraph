from __future__ import annotations

from collections import defaultdict
from itertools import product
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
    overlap_observations,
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
                "Exact enumeration of finite assignments, including scope-local capacity, "
                "overlap rules, waivers, and forced assignments; intended for bounded cases "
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
        forced_pairs = {item.key for item in problem.forced_assignments}

        def distinct_value(evidence_id: str, requirement_id: str) -> str:
            demand = demand_map[requirement_id]
            item = evidence_map[evidence_id]
            if demand.distinct_by == "course":
                return item.course_id
            if demand.distinct_by == "subject":
                course = problem.program.course_map().get(item.course_id)
                if course is not None and course.subject:
                    return course.subject
                return item.course_id.split(":")[-2] if ":" in item.course_id else item.course_id
            return evidence_id

        def can_assign(evidence_id: str, requirement_id: str) -> bool:
            demand = demand_map[requirement_id]
            current = requirement_assignments[requirement_id]
            if len(current) >= demand.demand:
                return False
            if demand.distinct_by in {"course", "subject"}:
                value = distinct_value(evidence_id, requirement_id)
                if any(distinct_value(item, requirement_id) == value for item in current):
                    return False
            return True

        def options_for(evidence_id: str) -> tuple[tuple[str, ...], ...]:
            by_resource: dict[tuple[str, str], list[str]] = defaultdict(list)
            for requirement_id in candidate_requirements[evidence_id]:
                demand = demand_map[requirement_id]
                by_resource[(demand.scope_id, demand.consumption_dimension)].append(
                    requirement_id
                )
            choices = [
                (None, *sorted(requirements))
                for _, requirements in sorted(by_resource.items())
            ]
            options: list[tuple[str, ...]] = []
            for selected_requirements in product(*choices):
                option = tuple(item for item in selected_requirements if item is not None)
                forced_for_item = {
                    requirement_id
                    for forced_evidence, requirement_id in forced_pairs
                    if forced_evidence == evidence_id
                }
                if not forced_for_item.issubset(set(option)):
                    continue
                options.append(option)
            return tuple(sorted(options, key=lambda item: (len(item), item)))

        def consider() -> None:
            nonlocal best
            if not forced_pairs.issubset({item.key for item in selected}):
                return
            if any(item.violated for item in overlap_observations(problem, selected)):
                return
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
            for option in options_for(evidence_id):
                if not all(can_assign(evidence_id, requirement_id) for requirement_id in option):
                    continue
                additions = [
                    Assignment(evidence_id=evidence_id, requirement_id=requirement_id)
                    for requirement_id in option
                ]
                for assignment in additions:
                    selected.append(assignment)
                    requirement_assignments[assignment.requirement_id].append(evidence_id)
                if not any(item.violated for item in overlap_observations(problem, selected)):
                    search(index + 1)
                for assignment in reversed(additions):
                    requirement_assignments[assignment.requirement_id].pop()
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
            best = best.model_copy(update={"solve_status": status, "is_optimal": False})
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
                candidate_edges=sum(
                    len(item.candidate_evidence_ids) for item in problem.leaf_demands
                ),
                assignments_selected=len(best.assignments) if best else 0,
                components=len(problem.components),
                wall_time_ms=elapsed,
                backend_details={"estimated_state_count": problem.estimated_state_count},
            ),
        )
