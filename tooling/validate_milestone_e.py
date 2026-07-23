from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

import yaml

from reqgraph.audit import run_audit
from reqgraph.benchmarking import compare_benchmark_reports
from reqgraph.compatibility import compare_schema_registries
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.runtime import (
    ExecutionRequest,
    ExecutionStatus,
    LocalExecutionManager,
    SQLiteExecutionStore,
)
from reqgraph.schemas import schema_registry
from reqgraph.telemetry import CancellationToken, TraceRecorder
from reqgraph.version import SCHEMA_VERSION, __version__
from reqgraph_scenarios.benchmarking import (
    ScenarioBenchmarkSuiteSpec,
    run_scenario_benchmark_suite,
)
from reqgraph_scenarios.schemas import scenario_schema_registry

ROOT = Path(__file__).resolve().parents[1]


def wait(store: SQLiteExecutionStore, job_id: str):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        job = store.get_job(job_id)
        assert job is not None
        if job.status in {
            ExecutionStatus.SUCCEEDED,
            ExecutionStatus.FAILED,
            ExecutionStatus.CANCELLED,
        }:
            return job
        time.sleep(0.01)
    raise AssertionError("runtime job did not complete")


def main() -> None:
    assert __version__ == "1.0.0"
    assert SCHEMA_VERSION == "milestone-e.v1"

    program = RequirementProgramVersion.model_validate(
        yaml.safe_load((ROOT / "examples/minimal/program.yaml").read_text(encoding="utf-8"))
    )
    evidence = EvidenceSnapshot.model_validate(
        yaml.safe_load((ROOT / "examples/minimal/evidence.yaml").read_text(encoding="utf-8"))
    )
    audit = run_audit(program, evidence, backend="exhaustive")
    assert audit.certificate is not None and audit.certificate.validation_passed
    assert audit.trace_bundle is not None and audit.trace_bundle.status.value == "ok"
    stage_names = {item.stage for item in audit.trace_bundle.stages}
    assert {
        "compile.base",
        "eligibility.build",
        "allocation.build",
        "solver.solve",
        "certificate.build",
    }.issubset(stage_names)

    report = run_scenario_benchmark_suite(
        ScenarioBenchmarkSuiteSpec(
            suite_name="milestone-e-validation",
            scenario_ids=("REQ-001", "ALC-002"),
            warmups=0,
            iterations=1,
        )
    )
    assert len(report.cases) == 2
    assert not compare_benchmark_reports(report, report).has_regressions

    current = {**schema_registry(), **scenario_schema_registry()}
    assert len(current) == 50
    baseline = json.loads(
        (ROOT / "compatibility/baselines/0.4.0.json").read_text(encoding="utf-8")
    )
    compatibility = compare_schema_registries(
        baseline,
        current,
        baseline_version="0.4.0",
        candidate_version="1.0.0",
    )
    assert compatibility.compatible
    assert compatibility.breaking_count == 0

    with tempfile.TemporaryDirectory() as directory:
        store = SQLiteExecutionStore(Path(directory) / "runtime.sqlite3")

        def handler(payload, token: CancellationToken, trace: TraceRecorder, progress):
            token.raise_if_cancelled()
            progress(0.5, "validating")
            with trace.span("validation.echo"):
                return {"received": payload}

        manager = LocalExecutionManager(store, {"echo": handler}, max_workers=1)
        job, created = manager.submit(
            ExecutionRequest(
                kind="echo",
                payload={"milestone": "E"},
                idempotency_key="milestone-e-validation",
            )
        )
        assert created
        duplicate, duplicate_created = manager.submit(
            ExecutionRequest(
                kind="echo",
                payload={"milestone": "E"},
                idempotency_key="milestone-e-validation",
            )
        )
        assert not duplicate_created and duplicate.job_id == job.job_id
        terminal = wait(store, job.job_id)
        assert terminal.status == ExecutionStatus.SUCCEEDED
        assert {artifact.kind.value for artifact in store.list_artifacts(job.job_id)} == {
            "result",
            "trace",
        }
        manager.shutdown()

    required_files = (
        "apps/studio/src/components/ReleaseLab.tsx",
        "benchmarks/suites/smoke.yaml",
        "docs/MILESTONE_E.md",
        "SECURITY.md",
        "CONTRIBUTING.md",
        "CHANGELOG.md",
    )
    for relative in required_files:
        assert (ROOT / relative).exists(), relative

    print(
        "Milestone E validation passed: telemetry, benchmarks, compatibility, "
        "durable operations, release contracts, and Studio release tooling are available."
    )


if __name__ == "__main__":
    main()
