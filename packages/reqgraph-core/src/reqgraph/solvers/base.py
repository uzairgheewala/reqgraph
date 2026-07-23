from __future__ import annotations

from typing import Protocol

from reqgraph.allocation import (
    AllocationProblem,
    ObjectiveProfile,
    SolutionSet,
    SolveLimits,
    SolverBackendName,
    SupportAssessment,
)


class AllocationBackend(Protocol):
    name: SolverBackendName

    def supports(self, problem: AllocationProblem) -> SupportAssessment:
        ...

    def solve(
        self,
        problem: AllocationProblem,
        objective: ObjectiveProfile,
        limits: SolveLimits,
    ) -> SolutionSet:
        ...
