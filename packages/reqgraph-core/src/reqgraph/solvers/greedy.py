from __future__ import annotations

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
    make_solution,
)


class GreedyBackend:
    name = SolverBackendName.GREEDY

    def supports(self, problem: AllocationProblem) -> SupportAssessment:
        return SupportAssessment(
            supported=True,
            backend=self.name,
            capability_region="Deterministic first-fit baseline for every finite allocation problem.",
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
        used_evidence: set[str] = set()
        assignments: list[Assignment] = []
        trace: list[SolverTraceStep] = []
        sequence = 0

        for demand in problem.leaf_demands:
            selected_courses: set[str] = set()
            selected = 0
            for evidence_id in sorted(demand.candidate_evidence_ids):
                sequence += 1
                if evidence_id in used_evidence:
                    trace.append(
                        SolverTraceStep(
                            sequence=sequence,
                            code="GREEDY_SKIP_USED",
                            message="Candidate was already consumed by an earlier requirement.",
                            evidence_id=evidence_id,
                            requirement_id=demand.requirement_id,
                        )
                    )
                    continue
                course_id = evidence_map[evidence_id].course_id
                if demand.distinct_by == "course" and course_id in selected_courses:
                    trace.append(
                        SolverTraceStep(
                            sequence=sequence,
                            code="GREEDY_SKIP_REPEAT",
                            message="Candidate repeats a course already selected for this requirement.",
                            evidence_id=evidence_id,
                            requirement_id=demand.requirement_id,
                        )
                    )
                    continue
                assignments.append(
                    Assignment(
                        evidence_id=evidence_id,
                        requirement_id=demand.requirement_id,
                    )
                )
                used_evidence.add(evidence_id)
                selected_courses.add(course_id)
                selected += 1
                trace.append(
                    SolverTraceStep(
                        sequence=sequence,
                        code="GREEDY_ASSIGN",
                        message="Selected the first currently available eligible candidate.",
                        evidence_id=evidence_id,
                        requirement_id=demand.requirement_id,
                        details={"selected_for_requirement": selected, "demand": demand.demand},
                    )
                )
                if selected >= demand.demand:
                    break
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
        elapsed = (perf_counter() - started) * 1000
        return SolutionSet(
            backend=self.name,
            solve_status=SolveStatus.FEASIBLE,
            support=self.supports(problem),
            primary=solution,
            stats=SolverStats(
                states_explored=len(trace),
                candidate_edges=sum(len(item.candidate_evidence_ids) for item in problem.leaf_demands),
                assignments_selected=len(assignments),
                components=len(problem.components),
                wall_time_ms=elapsed,
            ),
        )
