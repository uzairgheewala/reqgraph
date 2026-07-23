from __future__ import annotations

from typing import Literal

from pydantic import Field

from reqgraph.benchmarking import BenchmarkCase, BenchmarkReport, run_benchmark_suite
from reqgraph.common import FrozenModel
from reqgraph_scenarios.corpus import builtin_corpus
from reqgraph_scenarios.materialize import materialize_scenario
from reqgraph_scenarios.models import ScenarioSpec


class ScenarioBenchmarkSuiteSpec(FrozenModel):
    schema_version: Literal["scenario-benchmark-suite.v1"] = "scenario-benchmark-suite.v1"
    suite_name: str = "scenario-smoke"
    scenario_ids: tuple[str, ...] = ()
    warmups: int = Field(default=1, ge=0, le=20)
    iterations: int = Field(default=5, ge=1, le=100)


def scenario_to_benchmark_case(scenario: ScenarioSpec) -> BenchmarkCase:
    materialized = materialize_scenario(scenario)
    world = materialized.world
    profile = next(
        (
            item
            for item in scenario.execution_profiles
            if item.backend == scenario.oracle.authoritative_backend
        ),
        scenario.execution_profiles[0],
    )
    return BenchmarkCase(
        case_id=f"scenario:{scenario.scenario_id}",
        title=scenario.title,
        program=world.program,
        evidence=world.evidence,
        policies=world.policies,
        policy_stack=world.policy_stack,
        exceptions=world.exceptions,
        context=world.context,
        backend=profile.backend,
        objective=profile.objective,
        limits=profile.limits,
        tags=frozenset({"scenario", *scenario.tags, *[item.value for item in scenario.intent.families]}),
    )


def run_scenario_benchmark_suite(
    spec: ScenarioBenchmarkSuiteSpec,
    scenarios: tuple[ScenarioSpec, ...] | None = None,
) -> BenchmarkReport:
    available = scenarios or builtin_corpus()
    selected_ids = set(spec.scenario_ids)
    selected = tuple(
        item for item in available if not selected_ids or item.scenario_id in selected_ids
    )
    missing = sorted(selected_ids - {item.scenario_id for item in selected})
    if missing:
        raise ValueError(f"Unknown scenario IDs: {missing}")
    if not selected:
        raise ValueError("Benchmark suite contains no scenarios.")
    cases = tuple(scenario_to_benchmark_case(item) for item in selected)
    return run_benchmark_suite(
        spec.suite_name,
        cases,
        warmups=spec.warmups,
        iterations=spec.iterations,
        metadata={"scenario_ids": [item.scenario_id for item in selected]},
    )
