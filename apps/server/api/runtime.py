from __future__ import annotations

import atexit
import os
from datetime import date
from pathlib import Path
from threading import Lock

from reqgraph.allocation import ObjectiveProfile, SolveLimits, SolverBackendName
from reqgraph.audit import run_audit
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.exceptions import ExceptionSetVersion
from reqgraph.policies import AcademicPolicySet, PolicyStack
from reqgraph.runtime import LocalExecutionManager, SQLiteExecutionStore
from reqgraph.telemetry import CancellationToken, TraceRecorder
from reqgraph.temporal import TemporalContext
from reqgraph_scenarios.benchmarking import (
    ScenarioBenchmarkSuiteSpec,
    run_scenario_benchmark_suite,
)
from reqgraph_scenarios.execution import execute_scenario
from reqgraph_scenarios.models import ScenarioSpec

_MANAGER: LocalExecutionManager | None = None
_LOCK = Lock()


def _context(payload: dict) -> TemporalContext:
    value = payload.get("context") or {}
    if payload.get("as_of") and "as_of" not in value:
        value = {**value, "as_of": payload["as_of"]}
    if isinstance(value.get("as_of"), str):
        value = {**value, "as_of": date.fromisoformat(value["as_of"])}
    return TemporalContext.model_validate(value) if value else TemporalContext()


def _audit_handler(payload, token: CancellationToken, trace: TraceRecorder, progress):
    progress(0.05, "Validating audit inputs.")
    evidence = EvidenceSnapshot.model_validate(payload["evidence"])
    policies = AcademicPolicySet.model_validate(payload.get("policies", {}))
    stack = PolicyStack.model_validate(payload["policy_stack"]) if payload.get("policy_stack") else None
    exceptions = (
        ExceptionSetVersion.model_validate(payload["exceptions"])
        if payload.get("exceptions")
        else None
    )
    token.raise_if_cancelled()
    progress(0.15, "Executing semantic audit.")
    result = run_audit(
        payload["program"],
        evidence,
        policies,
        policy_stack=stack,
        exceptions=exceptions,
        context=_context(payload),
        backend=SolverBackendName(payload.get("backend", "auto")),
        objective=ObjectiveProfile.model_validate(payload.get("objective", {})),
        limits=SolveLimits.model_validate(payload.get("limits", {})),
        trace=trace,
        cancellation=token,
    )
    progress(0.95, "Persisting audit artifacts.")
    return result


def _scenario_handler(payload, token: CancellationToken, trace: TraceRecorder, progress):
    token.raise_if_cancelled()
    progress(0.1, "Materializing scenario.")
    with trace.span("scenario.execute"):
        result = execute_scenario(ScenarioSpec.model_validate(payload.get("scenario", payload)))
    token.raise_if_cancelled()
    progress(0.95, "Persisting scenario artifacts.")
    return result


def _benchmark_handler(payload, token: CancellationToken, trace: TraceRecorder, progress):
    token.raise_if_cancelled()
    progress(0.05, "Preparing benchmark suite.")
    spec = ScenarioBenchmarkSuiteSpec.model_validate(payload.get("spec", payload))
    with trace.span("benchmark.execute", suite_name=spec.suite_name):
        result = run_scenario_benchmark_suite(spec)
    token.raise_if_cancelled()
    progress(0.95, "Persisting benchmark report.")
    return result


def get_execution_manager() -> LocalExecutionManager:
    global _MANAGER
    if _MANAGER is not None:
        return _MANAGER
    with _LOCK:
        if _MANAGER is None:
            default_path = Path(__file__).resolve().parents[1] / "runtime.sqlite3"
            path = Path(os.getenv("REQGRAPH_RUNTIME_DB", str(default_path)))
            workers = max(1, int(os.getenv("REQGRAPH_RUNTIME_WORKERS", "2")))
            artifact_limit = max(100_000, int(os.getenv("REQGRAPH_MAX_ARTIFACT_BYTES", "10000000")))
            _MANAGER = LocalExecutionManager(
                SQLiteExecutionStore(path),
                {
                    "audit": _audit_handler,
                    "scenario": _scenario_handler,
                    "benchmark": _benchmark_handler,
                },
                max_workers=workers,
                max_artifact_bytes=artifact_limit,
            )
            atexit.register(_MANAGER.shutdown, wait=False)
    return _MANAGER
