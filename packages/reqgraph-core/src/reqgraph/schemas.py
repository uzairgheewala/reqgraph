from __future__ import annotations

from typing import Any

from reqgraph.allocation import (
    AllocationProblem,
    AllocationRun,
    AllocationSolution,
    SolutionSet,
    SolutionValidation,
    SolverComparison,
)
from reqgraph.compiler import CompilationArtifact
from reqgraph.eligibility import EligibilityGraph
from reqgraph.evaluation import EvaluationResult
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.solvers.service import ProgramSolveResult, ProgramSolverComparison

SCHEMA_MODELS = {
    "requirement-program.v1": RequirementProgramVersion,
    "evidence-snapshot.v1": EvidenceSnapshot,
    "compilation-artifact.v1": CompilationArtifact,
    "eligibility-graph.v1": EligibilityGraph,
    "evaluation-result.v1": EvaluationResult,
    "allocation-problem.v1": AllocationProblem,
    "allocation-solution.v1": AllocationSolution,
    "solution-set.v1": SolutionSet,
    "solution-validation.v1": SolutionValidation,
    "allocation-run.v1": AllocationRun,
    "solver-comparison.v1": SolverComparison,
    "program-solve-result.v1": ProgramSolveResult,
    "program-solver-comparison.v1": ProgramSolverComparison,
}


def schema_registry() -> dict[str, dict[str, Any]]:
    return {name: model.model_json_schema() for name, model in SCHEMA_MODELS.items()}


def get_schema(name: str) -> dict[str, Any] | None:
    model = SCHEMA_MODELS.get(name)
    return None if model is None else model.model_json_schema()
