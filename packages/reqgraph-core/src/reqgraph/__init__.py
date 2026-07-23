"""ReqGraph public API."""

from reqgraph.allocation import (
    ObjectiveProfile,
    SolveLimits,
    SolverBackendName,
    build_allocation_problem,
    validate_solution,
)
from reqgraph.audit import replay_audit, run_audit, run_versioned_audit
from reqgraph.benchmarking import compare_benchmark_reports, run_benchmark_suite
from reqgraph.certificates import compare_certificates
from reqgraph.compatibility import build_compatibility_manifest, compare_schema_registries
from reqgraph.compiler import compile_program, parse_document
from reqgraph.eligibility import build_eligibility_graph
from reqgraph.evaluation import evaluate_program
from reqgraph.exceptions import apply_exception_set
from reqgraph.explanations import project_explanation
from reqgraph.policies import resolve_policy_stack
from reqgraph.runtime import LocalExecutionManager, SQLiteExecutionStore
from reqgraph.solvers import compare_backends, solve_allocation, solve_program
from reqgraph.telemetry import CancellationToken, TraceRecorder
from reqgraph.version import __version__

__all__ = [
    "ObjectiveProfile",
    "SolveLimits",
    "SolverBackendName",
    "__version__",
    "CancellationToken",
    "LocalExecutionManager",
    "SQLiteExecutionStore",
    "TraceRecorder",
    "apply_exception_set",
    "build_compatibility_manifest",
    "build_allocation_problem",
    "build_eligibility_graph",
    "compare_backends",
    "compare_benchmark_reports",
    "compare_certificates",
    "compare_schema_registries",
    "compile_program",
    "evaluate_program",
    "parse_document",
    "project_explanation",
    "replay_audit",
    "resolve_policy_stack",
    "run_audit",
    "run_benchmark_suite",
    "run_versioned_audit",
    "solve_allocation",
    "solve_program",
    "validate_solution",
]
