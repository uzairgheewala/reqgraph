from __future__ import annotations

from typing import Any

from reqgraph_scenarios.benchmarking import ScenarioBenchmarkSuiteSpec
from reqgraph_scenarios.models import (
    BoundedUniverseResult,
    BoundedUniverseSpec,
    CoverageLedger,
    CoveragePlan,
    CoverageSignature,
    GeneratorSpec,
    MaterializedScenario,
    ScenarioExecution,
    ScenarioSemanticDiff,
    ScenarioSpec,
    SemanticKernel,
    ShrinkRequest,
    ShrinkResult,
    TransformationRequest,
)

SCENARIO_SCHEMA_MODELS = {
    "semantic-kernel.v1": SemanticKernel,
    "scenario.v1": ScenarioSpec,
    "materialized-scenario.v1": MaterializedScenario,
    "scenario-execution.v1": ScenarioExecution,
    "scenario-semantic-diff.v1": ScenarioSemanticDiff,
    "scenario-generator.v1": GeneratorSpec,
    "scenario-transformation-request.v1": TransformationRequest,
    "scenario-shrink-request.v1": ShrinkRequest,
    "scenario-shrink-result.v1": ShrinkResult,
    "coverage-signature.v1": CoverageSignature,
    "coverage-ledger.v1": CoverageLedger,
    "coverage-plan.v1": CoveragePlan,
    "bounded-universe.v1": BoundedUniverseSpec,
    "bounded-universe-result.v1": BoundedUniverseResult,
    "scenario-benchmark-suite.v1": ScenarioBenchmarkSuiteSpec,
}


def scenario_schema_registry() -> dict[str, dict[str, Any]]:
    return {name: model.model_json_schema() for name, model in SCENARIO_SCHEMA_MODELS.items()}


def get_scenario_schema(name: str) -> dict[str, Any] | None:
    model = SCENARIO_SCHEMA_MODELS.get(name)
    return None if model is None else model.model_json_schema()
