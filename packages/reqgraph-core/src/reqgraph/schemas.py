from __future__ import annotations

from typing import Any

from reqgraph.compiler import CompilationArtifact
from reqgraph.evaluation import EvaluationResult
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.eligibility import EligibilityGraph
from reqgraph.requirements import RequirementProgramVersion

SCHEMA_MODELS = {
    "requirement-program.v1": RequirementProgramVersion,
    "evidence-snapshot.v1": EvidenceSnapshot,
    "compilation-artifact.v1": CompilationArtifact,
    "eligibility-graph.v1": EligibilityGraph,
    "evaluation-result.v1": EvaluationResult,
}


def schema_registry() -> dict[str, dict[str, Any]]:
    return {name: model.model_json_schema() for name, model in SCHEMA_MODELS.items()}


def get_schema(name: str) -> dict[str, Any] | None:
    model = SCHEMA_MODELS.get(name)
    return None if model is None else model.model_json_schema()
