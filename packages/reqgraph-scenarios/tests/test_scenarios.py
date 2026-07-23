from __future__ import annotations

from reqgraph.outcomes import OutcomeStatus
from reqgraph_scenarios.corpus import builtin_corpus
from reqgraph_scenarios.coverage import build_coverage_ledger, classify_scenario, graph_motifs, plan_coverage
from reqgraph_scenarios.diffing import compare_scenario_executions
from reqgraph_scenarios.enumeration import enumerate_bounded_universe
from reqgraph_scenarios.execution import execute_scenario
from reqgraph_scenarios.generators import generate_scenario
from reqgraph_scenarios.materialize import materialize_scenario
from reqgraph_scenarios.models import (
    BoundedUniverseSpec,
    ExpectationContract,
    ExpectedAssignment,
    GeneratorSpec,
    MetamorphicRelation,
    ScenarioFamily,
    ScenarioRunStatus,
    ShrinkRequest,
    TransformationKind,
    TransformationSpec,
)
from reqgraph_scenarios.shrinking import shrink_scenario
from reqgraph_scenarios.transformations import transform_scenario


def test_builtin_corpus_executes_and_covers_all_families() -> None:
    executions = tuple(execute_scenario(item) for item in builtin_corpus())
    assert all(item.status == ScenarioRunStatus.PASSED for item in executions)
    ledger = build_coverage_ledger(executions)
    assert set(ledger.family_counts) == {family.value for family in ScenarioFamily}
    assert ledger.motif_counts["alternating_path"] >= 1
    assert plan_coverage(ledger).missing_families == ()


def test_alternating_path_materialization_preserves_kernel_assignment_semantics() -> None:
    scenario = next(item for item in builtin_corpus() if item.scenario_id == "ALC-002")
    materialized = materialize_scenario(scenario)
    assert materialized.source_kernel is not None
    execution = execute_scenario(scenario)
    assert execution.status == ScenarioRunStatus.PASSED
    authoritative = execution.oracle.authoritative_run
    assert authoritative is not None and authoritative.solution_set.primary is not None
    assignments = {
        (item.evidence_id, item.requirement_id)
        for item in authoritative.solution_set.primary.assignments
    }
    assert any(requirement_id == "narrow" for _, requirement_id in assignments)
    assert "alternating_path" in execution.coverage.eligibility_motifs


def test_generator_is_deterministic_and_motif_aware() -> None:
    spec = GeneratorSpec(motif="alternating_path", requirement_count=2, evidence_count=2, seed=17)
    left = generate_scenario(spec)
    right = generate_scenario(spec)
    assert left == right
    assert left.construction.kernel is not None
    assert "alternating_path" in graph_motifs(left.construction.kernel)
    assert execute_scenario(left).status == ScenarioRunStatus.PASSED


def test_reorder_transformation_preserves_semantic_execution() -> None:
    scenario = next(item for item in builtin_corpus() if item.scenario_id == "OBJ-001")
    transformed = transform_scenario(
        scenario,
        TransformationSpec(
            kind=TransformationKind.REORDER,
            relation=MetamorphicRelation.EQUIVALENT,
        ),
    )
    left = execute_scenario(scenario)
    right = execute_scenario(transformed)
    diff = compare_scenario_executions(left, right)
    assert diff.equivalent


def test_bounded_universe_deduplicates_isomorphic_graphs() -> None:
    result = enumerate_bounded_universe(
        BoundedUniverseSpec(requirement_count=2, evidence_count=2)
    )
    assert result.labeled_graph_count == 16
    assert result.accepted_labeled_graph_count == 9
    assert result.non_isomorphic_graph_count == 4
    assert result.feasible_count == 3
    assert result.infeasible_count == 1
    assert result.motif_counts["alternating_path"] == 1


def test_shrinker_removes_irrelevant_structure_while_preserving_failure() -> None:
    base = generate_scenario(
        GeneratorSpec(motif="alternating_path", requirement_count=2, evidence_count=2)
    )
    expanded = transform_scenario(
        base,
        TransformationSpec(
            kind=TransformationKind.SCALE_DISCONNECTED,
            parameters={"copies": 1},
        ),
    )
    failing = expanded.model_copy(
        update={
            "expectations": ExpectationContract(
                allowed_root_statuses=frozenset({OutcomeStatus.SATISFIED}),
                required_assignments=(
                    ExpectedAssignment(evidence_id="missing", requirement_id="R1"),
                ),
            )
        }
    )
    result = shrink_scenario(ShrinkRequest(scenario=failing, max_iterations=80))
    assert result.failure_preserved
    assert result.removed_edges > 0 or result.removed_evidence > 0 or result.removed_requirements > 0
    assert result.execution.status == ScenarioRunStatus.FAILED


def test_coverage_plan_proposes_missing_motifs() -> None:
    execution = execute_scenario(next(item for item in builtin_corpus() if item.scenario_id == "REQ-001"))
    plan = plan_coverage(build_coverage_ledger((execution,)))
    values = {(item.axis, item.value) for item in plan.gaps}
    assert ("eligibility_motif", "alternating_path") in values
    assert ("family", ScenarioFamily.VERSIONING.value) in values


def test_scenario_benchmark_suite_runs_selected_corpus_cases():
    from reqgraph_scenarios.benchmarking import (
        ScenarioBenchmarkSuiteSpec,
        run_scenario_benchmark_suite,
    )

    report = run_scenario_benchmark_suite(
        ScenarioBenchmarkSuiteSpec(
            suite_name="test-smoke",
            scenario_ids=("REQ-001", "ALC-002"),
            warmups=0,
            iterations=1,
        )
    )
    assert report.suite_name == "test-smoke"
    assert {case.case_id for case in report.cases} == {
        "scenario:REQ-001",
        "scenario:ALC-002",
    }
    assert all(case.last_trace.stages for case in report.cases)
