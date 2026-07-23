from __future__ import annotations

from pathlib import Path

from reqgraph.version import SCHEMA_VERSION, __version__
from reqgraph_scenarios.corpus import builtin_corpus, load_corpus
from reqgraph_scenarios.coverage import build_coverage_ledger, plan_coverage
from reqgraph_scenarios.diffing import compare_scenario_executions
from reqgraph_scenarios.enumeration import enumerate_bounded_universe
from reqgraph_scenarios.execution import execute_scenario
from reqgraph_scenarios.generators import generate_scenario
from reqgraph_scenarios.models import (
    BoundedUniverseSpec,
    GeneratorSpec,
    MetamorphicRelation,
    ScenarioFamily,
    ScenarioRunStatus,
    TransformationKind,
    TransformationSpec,
)
from reqgraph_scenarios.schemas import scenario_schema_registry
from reqgraph_scenarios.transformations import transform_scenario

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    assert __version__ in {"0.4.0", "1.0.0"}
    assert SCHEMA_VERSION in {"milestone-d.v1", "milestone-e.v1"}
    schemas = scenario_schema_registry()
    assert len(schemas) >= 14
    assert {"scenario.v1", "semantic-kernel.v1", "coverage-ledger.v1"} <= schemas.keys()

    source_corpus = builtin_corpus()
    file_corpus = load_corpus(ROOT / "examples" / "scenarios" / "corpus")
    assert len(source_corpus) == len(file_corpus) == 12
    executions = tuple(execute_scenario(item) for item in file_corpus)
    assert all(item.status == ScenarioRunStatus.PASSED for item in executions)

    ledger = build_coverage_ledger(executions)
    assert set(ledger.family_counts) == {family.value for family in ScenarioFamily}
    assert ledger.motif_counts["alternating_path"] >= 1
    plan = plan_coverage(ledger)
    assert not plan.missing_families

    alternating = next(item for item in executions if item.scenario.scenario_id == "ALC-002")
    divergence_codes = {str(item["code"]) for item in alternating.oracle.differential_divergences}
    assert {"STATUS_DIVERGENCE", "OBJECTIVE_DIVERGENCE"} <= divergence_codes
    assert alternating.oracle.authoritative_run is not None
    assert alternating.oracle.authoritative_run.validation is not None
    assert alternating.oracle.authoritative_run.validation.valid

    symmetric = next(item for item in file_corpus if item.scenario_id == "OBJ-001")
    reordered = transform_scenario(
        symmetric,
        TransformationSpec(
            kind=TransformationKind.REORDER,
            relation=MetamorphicRelation.EQUIVALENT,
        ),
    )
    assert compare_scenario_executions(
        execute_scenario(symmetric), execute_scenario(reordered)
    ).equivalent

    generated = generate_scenario(
        GeneratorSpec(motif="alternating_path", requirement_count=2, evidence_count=2, seed=23)
    )
    assert execute_scenario(generated).status == ScenarioRunStatus.PASSED

    universe = enumerate_bounded_universe(
        BoundedUniverseSpec(requirement_count=2, evidence_count=2)
    )
    assert universe.labeled_graph_count == 16
    assert universe.accepted_labeled_graph_count == 9
    assert universe.non_isomorphic_graph_count == 4
    assert universe.feasible_count == 3
    assert universe.infeasible_count == 1

    print(
        "Milestone D validation passed: "
        f"{len(executions)} corpus scenarios, {len(ledger.family_counts)} families, "
        f"{universe.non_isomorphic_graph_count} non-isomorphic 2x2 graphs"
    )


if __name__ == "__main__":
    main()
