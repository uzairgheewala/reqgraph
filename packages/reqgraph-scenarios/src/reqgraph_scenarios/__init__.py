"""ReqGraph scenario calculus public API."""

from reqgraph_scenarios.benchmarking import (
    ScenarioBenchmarkSuiteSpec,
    run_scenario_benchmark_suite,
    scenario_to_benchmark_case,
)
from reqgraph_scenarios.corpus import builtin_corpus, export_builtin_corpus, load_corpus
from reqgraph_scenarios.coverage import (
    build_coverage_ledger,
    classify_scenario,
    graph_motifs,
    plan_coverage,
)
from reqgraph_scenarios.diffing import compare_scenario_executions
from reqgraph_scenarios.enumeration import enumerate_bounded_universe
from reqgraph_scenarios.execution import execute_scenario
from reqgraph_scenarios.generators import generate_scenario
from reqgraph_scenarios.materialize import materialize_scenario
from reqgraph_scenarios.models import (
    BoundedUniverseResult,
    BoundedUniverseSpec,
    ConstructionMode,
    ConstructionSpec,
    CoverageLedger,
    CoveragePlan,
    CoverageSignature,
    ExecutionProfile,
    ExpectationContract,
    GeneratorSpec,
    MaterializedScenario,
    MetamorphicRelation,
    OracleKind,
    OracleSpec,
    ScenarioExecution,
    ScenarioFamily,
    ScenarioRunStatus,
    ScenarioSemanticDiff,
    ScenarioSpec,
    SemanticKernel,
    ShrinkRequest,
    ShrinkResult,
    TransformationKind,
    TransformationRequest,
    TransformationSpec,
)
from reqgraph_scenarios.registry import FAMILY_REGISTRY, family_registry
from reqgraph_scenarios.shrinking import shrink_scenario
from reqgraph_scenarios.transformations import transform_scenario

__all__ = [
    "BoundedUniverseResult",
    "BoundedUniverseSpec",
    "ConstructionMode",
    "ConstructionSpec",
    "CoverageLedger",
    "CoveragePlan",
    "CoverageSignature",
    "ExecutionProfile",
    "ExpectationContract",
    "FAMILY_REGISTRY",
    "GeneratorSpec",
    "MaterializedScenario",
    "MetamorphicRelation",
    "OracleKind",
    "OracleSpec",
    "ScenarioBenchmarkSuiteSpec",
    "ScenarioExecution",
    "ScenarioFamily",
    "ScenarioRunStatus",
    "ScenarioSemanticDiff",
    "ScenarioSpec",
    "SemanticKernel",
    "ShrinkRequest",
    "ShrinkResult",
    "TransformationKind",
    "TransformationRequest",
    "TransformationSpec",
    "build_coverage_ledger",
    "builtin_corpus",
    "classify_scenario",
    "compare_scenario_executions",
    "enumerate_bounded_universe",
    "execute_scenario",
    "export_builtin_corpus",
    "family_registry",
    "generate_scenario",
    "graph_motifs",
    "load_corpus",
    "materialize_scenario",
    "plan_coverage",
    "run_scenario_benchmark_suite",
    "scenario_to_benchmark_case",
    "shrink_scenario",
    "transform_scenario",
]
