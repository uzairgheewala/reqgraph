from __future__ import annotations

import atexit
import os
from pathlib import Path
from threading import Lock
from typing import Any

from pydantic import BaseModel
from reqgraph.operations import native_handlers
from reqgraph.runtime import (
    ExecutionHandler,
    LocalExecutionManager,
    ProgressCallback,
    SQLiteExecutionStore,
)
from reqgraph.telemetry import CancellationToken, TraceRecorder
from reqgraph_scenarios.benchmarking import (
    ScenarioBenchmarkSuiteSpec,
    run_scenario_benchmark_suite,
)
from reqgraph_scenarios.execution import execute_scenario
from reqgraph_scenarios.models import ScenarioSpec

_MANAGER: LocalExecutionManager | None = None
_LOCK = Lock()


def _scenario_handler(
    payload: dict[str, Any],
    token: CancellationToken,
    trace: TraceRecorder,
    progress: ProgressCallback,
) -> BaseModel:
    token.raise_if_cancelled()
    progress(0.1, "Materializing scenario.")
    with trace.span("scenario.execute"):
        result = execute_scenario(ScenarioSpec.model_validate(payload.get("scenario", payload)))
    token.raise_if_cancelled()
    progress(0.95, "Persisting scenario artifacts.")
    return result


def _benchmark_handler(
    payload: dict[str, Any],
    token: CancellationToken,
    trace: TraceRecorder,
    progress: ProgressCallback,
) -> BaseModel:
    token.raise_if_cancelled()
    progress(0.05, "Preparing benchmark suite.")
    spec = ScenarioBenchmarkSuiteSpec.model_validate(payload.get("spec", payload))
    with trace.span("benchmark.execute", suite_name=spec.suite_name):
        result = run_scenario_benchmark_suite(spec)
    token.raise_if_cancelled()
    progress(0.95, "Persisting benchmark report.")
    return result


def execution_handlers() -> dict[str, ExecutionHandler]:
    return {**native_handlers(), "scenario": _scenario_handler, "benchmark": _benchmark_handler}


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
                SQLiteExecutionStore(
                    path,
                    lease_ttl_ns=int(os.getenv("REQGRAPH_LEASE_TTL_MS", "30000")) * 1_000_000,
                    max_attempts=int(os.getenv("REQGRAPH_MAX_ATTEMPTS", "3")),
                ),
                execution_handlers(),
                max_workers=workers,
                max_artifact_bytes=artifact_limit,
            )
            atexit.register(_MANAGER.shutdown, wait=False)
    return _MANAGER
