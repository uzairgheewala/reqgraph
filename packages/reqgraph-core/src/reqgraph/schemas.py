from __future__ import annotations

from typing import Any

from reqgraph.allocation import (
    AllocationProblem,
    AllocationRun,
    AllocationSolution,
    ObjectiveProfile,
    SolutionSet,
    SolutionValidation,
    SolverComparison,
)
from reqgraph.audit import AuditReplayResult, AuditResult
from reqgraph.benchmarking import BenchmarkComparison, BenchmarkReport
from reqgraph.compatibility import CompatibilityManifest, SchemaCompatibilityReport
from reqgraph.certificates import AuditCertificate, CertificateComparison
from reqgraph.compiler import CompilationArtifact
from reqgraph.contributions import ContributionLedger
from reqgraph.eligibility import EligibilityGraph
from reqgraph.evaluation import EvaluationResult
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.exceptions import ExceptionOverlayArtifact, ExceptionSetVersion
from reqgraph.explanations import ExplanationGraph, ExplanationProjection
from reqgraph.policies import AcademicPolicySet, PolicyResolution, PolicyStack
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.runtime import ExecutionArtifact, ExecutionJob, ExecutionRequest
from reqgraph.solvers.service import ProgramSolveResult, ProgramSolverComparison
from reqgraph.telemetry import TraceBundle
from reqgraph.temporal import TemporalContext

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
    "objective-profile.v1": ObjectiveProfile,
    "academic-policy-set.v1": AcademicPolicySet,
    "policy-stack.v1": PolicyStack,
    "policy-resolution.v1": PolicyResolution,
    "exception-set.v1": ExceptionSetVersion,
    "exception-overlay.v1": ExceptionOverlayArtifact,
    "temporal-context.v1": TemporalContext,
    "contribution-ledger.v1": ContributionLedger,
    "explanation-graph.v1": ExplanationGraph,
    "explanation-projection.v1": ExplanationProjection,
    "audit-certificate.v1": AuditCertificate,
    "certificate-comparison.v1": CertificateComparison,
    "audit-result.v1": AuditResult,
    "audit-replay-result.v1": AuditReplayResult,
    "trace-bundle.v1": TraceBundle,
    "benchmark-report.v1": BenchmarkReport,
    "benchmark-comparison.v1": BenchmarkComparison,
    "compatibility-manifest.v1": CompatibilityManifest,
    "schema-compatibility-report.v1": SchemaCompatibilityReport,
    "execution-request.v1": ExecutionRequest,
    "execution-job.v1": ExecutionJob,
    "execution-artifact.v1": ExecutionArtifact,
}


def schema_registry() -> dict[str, dict[str, Any]]:
    return {name: model.model_json_schema() for name, model in SCHEMA_MODELS.items()}


def get_schema(name: str) -> dict[str, Any] | None:
    model = SCHEMA_MODELS.get(name)
    return None if model is None else model.model_json_schema()
