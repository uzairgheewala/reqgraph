from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from reqgraph.audit import run_audit
from reqgraph.benchmarking import (
    BenchmarkCase,
    BenchmarkReport,
    compare_benchmark_reports,
    run_benchmark_suite,
)
from reqgraph.common import Diagnostic, Severity
from reqgraph.compatibility import (
    CompatibilityImpact,
    build_compatibility_manifest,
    compare_schema_registries,
)
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.runtime import (
    ExecutionJob,
    ExecutionRequest,
    ExecutionStatus,
    LocalExecutionManager,
    ProgressCallback,
    SQLiteExecutionStore,
)
from reqgraph.schemas import schema_registry
from reqgraph.telemetry import (
    CancellationToken,
    ExecutionCancelled,
    SpanStatus,
    TraceRecorder,
)


def _program_and_evidence(
    simple_program_data: dict[str, Any], simple_evidence_data: dict[str, Any]
) -> tuple[RequirementProgramVersion, EvidenceSnapshot]:
    return (
        RequirementProgramVersion.model_validate(simple_program_data),
        EvidenceSnapshot.model_validate(simple_evidence_data),
    )


def test_audit_emits_stage_telemetry(
    simple_program_data: dict[str, Any], simple_evidence_data: dict[str, Any]
) -> None:
    program, evidence = _program_and_evidence(simple_program_data, simple_evidence_data)
    result = run_audit(program, evidence, backend="exhaustive")
    assert result.trace_bundle is not None
    stages = {item.stage for item in result.trace_bundle.stages}
    assert "compile.base" in stages
    assert "eligibility.build" in stages
    assert "solver.solve" in stages
    assert "certificate.build" in stages
    assert (
        result.trace_bundle.duration_ms
        >= sum(item.duration_ms for item in result.trace_bundle.stages) * 0.5
    )


def test_benchmark_suite_and_regression_comparison(
    simple_program_data: dict[str, Any], simple_evidence_data: dict[str, Any]
) -> None:
    program, evidence = _program_and_evidence(simple_program_data, simple_evidence_data)
    case = BenchmarkCase(
        case_id="benchmark:simple",
        title="Simple audit",
        program=program,
        evidence=evidence,
        backend="exhaustive",
    )
    baseline = run_benchmark_suite("smoke", (case,), warmups=0, iterations=2)
    assert baseline.cases[0].total.count == 2
    assert baseline.cases[0].last_trace.stages

    candidate_data = baseline.model_dump(mode="python")
    candidate_data["report_id"] = "benchmark:candidate"
    candidate_data["cases"][0]["total"]["median_ms"] *= 2
    candidate_data["cases"][0]["total"]["mean_ms"] *= 2
    candidate_data["cases"][0]["total"]["p95_ms"] *= 2
    candidate_data["cases"][0]["total"]["maximum_ms"] *= 2
    candidate = BenchmarkReport.model_validate(candidate_data)
    comparison = compare_benchmark_reports(baseline, candidate, threshold_percent=20)
    assert comparison.has_regressions
    assert any(
        item.case_id == "benchmark:simple"
        and item.stage == "total"
        and item.status.value == "regressed"
        for item in comparison.regressions
    )


def test_schema_compatibility_detects_additive_and_breaking_changes() -> None:
    baseline = {
        "demo.v1": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        }
    }
    additive = {
        "demo.v1": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "description": {"type": "string"},
            },
            "required": ["name"],
        }
    }
    additive_report = compare_schema_registries(baseline, additive)
    assert additive_report.compatible
    assert any(item.impact == CompatibilityImpact.ADDITIVE for item in additive_report.changes)

    breaking = {
        "demo.v1": {
            "type": "object",
            "properties": {"name": {"type": "integer"}},
            "required": ["name"],
        }
    }
    breaking_report = compare_schema_registries(baseline, breaking)
    assert not breaking_report.compatible
    assert breaking_report.breaking_count >= 1

    manifest = build_compatibility_manifest(schema_registry())
    assert "audit-result.v1" in manifest.public_schemas
    assert manifest.schema_fingerprints["audit-result.v1"].startswith("sha256:")


def _wait_for_terminal(
    store: SQLiteExecutionStore, job_id: str, timeout: float = 5.0
) -> ExecutionJob:
    deadline = time.monotonic() + timeout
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
    raise AssertionError("execution did not reach a terminal status")


def test_durable_runtime_success_idempotency_and_recovery(tmp_path: Path) -> None:
    store = SQLiteExecutionStore(tmp_path / "runtime.sqlite3")

    def echo(
        payload: dict[str, Any],
        token: CancellationToken,
        trace: TraceRecorder,
        progress: ProgressCallback,
    ) -> dict[str, Any]:
        token.raise_if_cancelled()
        progress(0.5, "halfway")
        with trace.span("echo"):
            return {"echo": payload["value"]}

    manager = LocalExecutionManager(store, {"echo": echo}, max_workers=1)
    request = ExecutionRequest(kind="echo", payload={"value": 7}, idempotency_key="same")
    job, created = manager.submit(request)
    assert created
    duplicate, duplicate_created = manager.submit(request)
    assert not duplicate_created
    assert duplicate.job_id == job.job_id

    terminal = _wait_for_terminal(store, job.job_id)
    assert terminal.status == ExecutionStatus.SUCCEEDED
    artifacts = store.list_artifacts(job.job_id)
    assert {item.kind.value for item in artifacts} == {"result", "trace"}
    result = next(item for item in artifacts if item.kind.value == "result")
    assert result.payload == {"echo": 7}
    manager.shutdown()


def test_runtime_cooperative_cancellation(tmp_path: Path) -> None:
    store = SQLiteExecutionStore(tmp_path / "runtime.sqlite3")

    def slow(
        _payload: dict[str, Any],
        token: CancellationToken,
        _trace: TraceRecorder,
        progress: ProgressCallback,
    ) -> dict[str, Any]:
        for index in range(100):
            time.sleep(0.005)
            progress(index / 100, "working")
            token.raise_if_cancelled()
        raise ExecutionCancelled("expected test cancellation")

    manager = LocalExecutionManager(store, {"slow": slow}, max_workers=1)
    job, _ = manager.submit(ExecutionRequest(kind="slow", payload={}))
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        current = store.get_job(job.job_id)
        assert current is not None
        if current.status == ExecutionStatus.RUNNING:
            break
        time.sleep(0.01)
    manager.cancel(job.job_id)
    terminal = _wait_for_terminal(store, job.job_id)
    assert terminal.status == ExecutionStatus.CANCELLED
    assert terminal.cancel_requested
    manager.shutdown()


def test_trace_finish_is_idempotent_and_freezes_events() -> None:
    trace = TraceRecorder("test.trace")
    trace.event("input", "accepted")
    first = trace.finish(SpanStatus.OK, result="complete")
    trace.event("late", "ignored")
    trace.diagnostic(
        Diagnostic(code="LATE", severity=Severity.WARNING, message="ignored after finish")
    )
    second = trace.finish(SpanStatus.ERROR, result="changed")

    assert first is second
    assert second.status == SpanStatus.OK
    assert second.attributes == {"result": "complete"}
    assert all(event.stage != "late" for event in second.events)
    assert not second.diagnostics


def test_audit_honors_pre_cancelled_token(
    simple_program_data: dict[str, Any], simple_evidence_data: dict[str, Any]
) -> None:
    program, evidence = _program_and_evidence(simple_program_data, simple_evidence_data)
    token = CancellationToken()
    token.cancel()
    trace = TraceRecorder("audit.cancelled")

    with pytest.raises(ExecutionCancelled):
        run_audit(program, evidence, backend="exhaustive", cancellation=token, trace=trace)

    assert trace.finish().status == SpanStatus.CANCELLED


def test_schema_compatibility_recurses_into_definitions_and_items() -> None:
    baseline = {
        "nested.v1": {
            "type": "array",
            "items": {"$ref": "#/$defs/Item"},
            "$defs": {
                "Item": {
                    "type": "object",
                    "properties": {"count": {"type": "integer"}},
                    "required": ["count"],
                }
            },
        }
    }
    candidate = {
        "nested.v1": {
            "type": "array",
            "items": {"$ref": "#/$defs/Item"},
            "$defs": {
                "Item": {
                    "type": "object",
                    "properties": {"count": {"type": "string"}},
                    "required": ["count"],
                }
            },
        }
    }

    report = compare_schema_registries(baseline, candidate)
    assert not report.compatible
    assert any(
        change.path == "/$defs/Item/properties/count/type" and change.code == "SCHEMA_TYPE_CHANGED"
        for change in report.changes
    )


def test_durable_runtime_preserves_queued_jobs_after_restart(tmp_path: Path) -> None:
    database = tmp_path / "runtime.sqlite3"
    first_store = SQLiteExecutionStore(database)
    queued, created = first_store.create_job(ExecutionRequest(kind="echo", payload={}))
    assert created
    assert queued.status == ExecutionStatus.QUEUED

    restarted_store = SQLiteExecutionStore(database)
    recovered = restarted_store.get_job(queued.job_id)
    assert recovered is not None
    assert recovered.status == ExecutionStatus.QUEUED
    assert recovered.finished_at is None
    lease = restarted_store.claim("restarted")
    assert lease is not None and lease.job_id == queued.job_id
    assert first_store.claim("peer") is None
