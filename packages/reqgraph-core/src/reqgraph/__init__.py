"""ReqGraph public API."""

from reqgraph.allocation import (
    ObjectiveProfile,
    SolveLimits,
    SolverBackendName,
    build_allocation_problem,
    validate_solution,
)
from reqgraph.compiler import compile_program, parse_document
from reqgraph.eligibility import build_eligibility_graph
from reqgraph.evaluation import evaluate_program
from reqgraph.solvers import compare_backends, solve_allocation, solve_program
from reqgraph.version import __version__

__all__ = [
    "ObjectiveProfile",
    "SolveLimits",
    "SolverBackendName",
    "__version__",
    "build_allocation_problem",
    "build_eligibility_graph",
    "compare_backends",
    "compile_program",
    "evaluate_program",
    "parse_document",
    "solve_allocation",
    "solve_program",
    "validate_solution",
]
