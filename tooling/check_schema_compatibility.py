from __future__ import annotations

import argparse
import json
from pathlib import Path

from reqgraph.compatibility import compare_schema_registries
from reqgraph.schemas import schema_registry
from reqgraph_scenarios.schemas import scenario_schema_registry


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", default="compatibility/baselines/0.4.0.json")
    parser.add_argument("--report", default="compatibility/latest-report.json")
    parser.add_argument("--allow-breaking", action="store_true")
    args = parser.parse_args()

    baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    candidate = {**schema_registry(), **scenario_schema_registry()}
    report = compare_schema_registries(
        baseline,
        candidate,
        baseline_version=Path(args.baseline).stem,
        candidate_version="1.0.0",
    )
    target = Path(args.report)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(report.model_dump(mode="json", exclude_none=True), indent=2),
        encoding="utf-8",
    )
    print(f"compatible={report.compatible} breaking={report.breaking_count} additive={report.additive_count}")
    if not report.compatible and not args.allow_breaking:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
