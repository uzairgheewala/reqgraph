from __future__ import annotations

import argparse
import json
from pathlib import Path

from reqgraph.benchmarking import BenchmarkReport, compare_benchmark_reports


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    parser.add_argument("--threshold-percent", type=float, default=20.0)
    parser.add_argument("--output")
    parser.add_argument("--allow-regressions", action="store_true")
    args = parser.parse_args()
    baseline = BenchmarkReport.model_validate_json(Path(args.baseline).read_text(encoding="utf-8"))
    candidate = BenchmarkReport.model_validate_json(Path(args.candidate).read_text(encoding="utf-8"))
    comparison = compare_benchmark_reports(
        baseline,
        candidate,
        threshold_percent=args.threshold_percent,
    )
    payload = comparison.model_dump(mode="json", exclude_none=True)
    if args.output:
        Path(args.output).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(
        f"regressions={sum(item.status.value == 'regressed' for item in comparison.regressions)} "
        f"has_regressions={comparison.has_regressions}"
    )
    if comparison.has_regressions and not args.allow_regressions:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
