from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from reqgraph_scenarios.benchmarking import (
    ScenarioBenchmarkSuiteSpec,
    run_scenario_benchmark_suite,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("suite")
    parser.add_argument("--output")
    args = parser.parse_args()
    spec = ScenarioBenchmarkSuiteSpec.model_validate(
        yaml.safe_load(Path(args.suite).read_text(encoding="utf-8"))
    )
    report = run_scenario_benchmark_suite(spec)
    output = Path(args.output) if args.output else Path("benchmarks/reports") / f"{spec.suite_name}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report.model_dump(mode="json", exclude_none=True), indent=2),
        encoding="utf-8",
    )
    print(output)
    for case in report.cases:
        print(
            f"{case.case_id}: median={case.total.median_ms:.3f}ms "
            f"p95={case.total.p95_ms:.3f}ms backend={case.backend.value}"
        )


if __name__ == "__main__":
    main()
