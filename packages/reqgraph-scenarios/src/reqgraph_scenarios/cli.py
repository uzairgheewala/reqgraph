from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from reqgraph_scenarios.benchmarking import ScenarioBenchmarkSuiteSpec, run_scenario_benchmark_suite
from reqgraph_scenarios.corpus import builtin_corpus, export_builtin_corpus, load_corpus
from reqgraph_scenarios.coverage import build_coverage_ledger, plan_coverage
from reqgraph_scenarios.diffing import compare_scenario_executions
from reqgraph_scenarios.enumeration import enumerate_bounded_universe
from reqgraph_scenarios.execution import execute_scenario
from reqgraph_scenarios.generators import generate_scenario
from reqgraph_scenarios.models import (
    BoundedUniverseSpec,
    GeneratorSpec,
    ScenarioSpec,
    ShrinkRequest,
    TransformationSpec,
)
from reqgraph_scenarios.shrinking import shrink_scenario
from reqgraph_scenarios.transformations import transform_scenario


def _load(path: str) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _dump(value) -> None:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json", exclude_none=True)
    print(json.dumps(value, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(prog="reqgraph-scenarios")
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run")
    run_cmd.add_argument("scenario")

    generate_cmd = sub.add_parser("generate")
    generate_cmd.add_argument("--requirements", type=int, default=2)
    generate_cmd.add_argument("--evidence", type=int, default=2)
    generate_cmd.add_argument("--probability", type=float, default=0.5)
    generate_cmd.add_argument(
        "--motif",
        choices=["random", "alternating_path", "hall_deficiency", "symmetric", "disconnected", "fork", "join"],
        default="random",
    )
    generate_cmd.add_argument("--seed", type=int, default=0)

    transform_cmd = sub.add_parser("transform")
    transform_cmd.add_argument("scenario")
    transform_cmd.add_argument("transformation")

    shrink_cmd = sub.add_parser("shrink")
    shrink_cmd.add_argument("scenario")
    shrink_cmd.add_argument("--failure-kind", choices=["expectation", "differential"], default="expectation")
    shrink_cmd.add_argument("--max-iterations", type=int, default=100)

    enumerate_cmd = sub.add_parser("enumerate")
    enumerate_cmd.add_argument("--requirements", type=int, default=2)
    enumerate_cmd.add_argument("--evidence", type=int, default=2)
    enumerate_cmd.add_argument("--include-scenarios", action="store_true")

    corpus_cmd = sub.add_parser("corpus")
    corpus_cmd.add_argument("--path")
    corpus_cmd.add_argument("--export")
    corpus_cmd.add_argument("--execute", action="store_true")

    benchmark_cmd = sub.add_parser("benchmark")
    benchmark_cmd.add_argument("--scenario", action="append", default=[])
    benchmark_cmd.add_argument("--warmups", type=int, default=1)
    benchmark_cmd.add_argument("--iterations", type=int, default=5)
    benchmark_cmd.add_argument("--suite-name", default="scenario-smoke")
    benchmark_cmd.add_argument("--output")

    diff_cmd = sub.add_parser("diff")
    diff_cmd.add_argument("left")
    diff_cmd.add_argument("right")

    args = parser.parse_args()
    if args.command == "run":
        result = execute_scenario(ScenarioSpec.model_validate(_load(args.scenario)))
    elif args.command == "generate":
        result = generate_scenario(
            GeneratorSpec(
                requirement_count=args.requirements,
                evidence_count=args.evidence,
                edge_probability=args.probability,
                motif=args.motif,
                seed=args.seed,
            )
        )
    elif args.command == "transform":
        result = transform_scenario(
            ScenarioSpec.model_validate(_load(args.scenario)),
            TransformationSpec.model_validate(_load(args.transformation)),
        )
    elif args.command == "shrink":
        result = shrink_scenario(
            ShrinkRequest(
                scenario=ScenarioSpec.model_validate(_load(args.scenario)),
                failure_kind=args.failure_kind,
                max_iterations=args.max_iterations,
            )
        )
    elif args.command == "enumerate":
        result = enumerate_bounded_universe(
            BoundedUniverseSpec(
                requirement_count=args.requirements,
                evidence_count=args.evidence,
                materialize_scenarios=args.include_scenarios,
            )
        )
    elif args.command == "corpus":
        if args.export:
            _dump([str(path) for path in export_builtin_corpus(Path(args.export))])
            return
        scenarios = load_corpus(Path(args.path)) if args.path else builtin_corpus()
        if args.execute:
            executions = tuple(execute_scenario(item) for item in scenarios)
            result = {
                "executions": [item.model_dump(mode="json", exclude_none=True) for item in executions],
                "ledger": build_coverage_ledger(executions).model_dump(mode="json", exclude_none=True),
                "plan": plan_coverage(build_coverage_ledger(executions)).model_dump(mode="json", exclude_none=True),
            }
        else:
            result = {"scenarios": [item.model_dump(mode="json", exclude_none=True) for item in scenarios]}
    elif args.command == "benchmark":
        result = run_scenario_benchmark_suite(
            ScenarioBenchmarkSuiteSpec(
                suite_name=args.suite_name,
                scenario_ids=tuple(args.scenario),
                warmups=args.warmups,
                iterations=args.iterations,
            )
        )
        if args.output:
            Path(args.output).write_text(
                json.dumps(result.model_dump(mode="json", exclude_none=True), indent=2),
                encoding="utf-8",
            )
    else:
        left = execute_scenario(ScenarioSpec.model_validate(_load(args.left)))
        right = execute_scenario(ScenarioSpec.model_validate(_load(args.right)))
        result = compare_scenario_executions(left, right)
    _dump(result)


if __name__ == "__main__":
    main()
