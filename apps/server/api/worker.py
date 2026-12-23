"""Run from apps/server with the two source packages installed or on PYTHONPATH."""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from reqgraph.runtime import (
    ExecutionHandler,
    ExecutionWorker,
    ProgressCallback,
    SQLiteExecutionStore,
)
from reqgraph.telemetry import CancellationToken, TraceRecorder

from api.runtime import execution_handlers


def _hold(handler: ExecutionHandler) -> ExecutionHandler:
    def execute(
        payload: dict[str, Any],
        token: CancellationToken,
        trace: TraceRecorder,
        progress: ProgressCallback,
    ) -> Any:
        result = handler(payload, token, trace, progress)
        progress(0.98, "Computed, waiting for publication barrier.")
        # Still inside the handler. ExecutionWorker keeps renewing throughout.
        if sys.stdin.readline().strip() != "release":
            raise RuntimeError("Publication barrier closed")
        return result

    return execute


def _controlled(worker: ExecutionWorker, poll: float) -> None:
    """Line protocol for warm workers. One drain or targeted recovery per command."""
    print("ready", flush=True)
    for command in sys.stdin:
        target = command.strip()
        if target == "drain":
            initial = worker.store.lock_errors
            while (lease := worker.run_once()) is not None:
                print(json.dumps([lease.job_id, time.monotonic_ns()]), flush=True)
            print(f"done {worker.store.lock_errors - initial}", flush=True)
        else:
            module = "ortools.sat.python.cp_model"
            cold = module not in sys.modules
            print("watching", flush=True)
            while worker.run_once(job_id=target) is None:
                time.sleep(poll)
            print(
                json.dumps([target, time.monotonic_ns(), cold and module in sys.modules]),
                flush=True,
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Consume the local reqgraph WAL queue.")
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--worker-id", default=uuid.uuid4().hex)
    parser.add_argument("--lease-ttl-ms", type=int, default=30000)
    parser.add_argument("--max-artifact-bytes", type=int, default=10_000_000)
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--fault", choices=("crash_after_claim", "crash_mid_execution", "stall_beyond_lease_ttl")
    )
    parser.add_argument("--poll-ms", type=int, default=100)
    parser.add_argument("--controlled", action="store_true", help="Read drain or job IDs on stdin")
    parser.add_argument(
        "--hold-before-commit", action="store_true", help="Keep renewing until stdin release"
    )
    args = parser.parse_args()
    if args.poll_ms <= 0 or (args.controlled and args.once):
        parser.error("Use a positive poll interval and only one worker mode")
    if args.hold_before_commit and (not args.once or args.fault):
        parser.error("Live hold requires --once without --fault")
    if args.fault and not args.once:
        parser.error("--fault requires --once")
    store = SQLiteExecutionStore(args.db, lease_ttl_ns=args.lease_ttl_ms * 1_000_000)
    handlers = execution_handlers()
    if args.hold_before_commit:
        handlers = {kind: _hold(handler) for kind, handler in handlers.items()}
    worker = ExecutionWorker(
        store, handlers, args.worker_id, max_artifact_bytes=args.max_artifact_bytes
    )
    if args.controlled:
        _controlled(worker, args.poll_ms / 1000)
    elif args.once:
        worker.run_once(fault=args.fault)
    else:
        worker.run_forever(threading.Event(), poll_seconds=args.poll_ms / 1000)


if __name__ == "__main__":
    main()
