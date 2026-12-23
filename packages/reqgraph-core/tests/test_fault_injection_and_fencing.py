from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from reqgraph.canonical import canonical_json
from reqgraph.evaluation import evaluate_program
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.operations import native_handlers
from reqgraph.runtime import (
    ArtifactKind,
    ExecutionJob,
    ExecutionRequest,
    ExecutionStatus,
    ExecutionWorker,
    Fault,
    IdempotencyConflictError,
    InjectedCrash,
    Lease,
    LocalExecutionManager,
    PermanentError,
    ProgressCallback,
    SQLiteExecutionStore,
    StaleLeaseError,
)
from reqgraph.telemetry import CancellationToken, TraceRecorder


class Clock:
    now = 1_000_000_000

    def __call__(self) -> int:
        return self.now


@pytest.fixture
def request_data(
    simple_program_data: dict[str, Any], simple_evidence_data: dict[str, Any]
) -> ExecutionRequest:
    return ExecutionRequest(
        kind="evaluate",
        payload={"program": simple_program_data, "evidence": simple_evidence_data},
        idempotency_key="same",
    )


def test_concurrent_submission(tmp_path: Path, request_data: ExecutionRequest) -> None:
    path = tmp_path / "shared.sqlite3"
    barrier = threading.Barrier(8)

    def submit(i: int) -> tuple[ExecutionJob, bool]:
        barrier.wait(timeout=10)
        store = SQLiteExecutionStore(path)
        payload = dict(reversed(request_data.payload.items())) if i % 2 else request_data.payload
        return store.create_job(request_data.model_copy(update={"payload": payload}))

    with ThreadPoolExecutor(max_workers=8) as pool:
        submissions = list(pool.map(submit, range(8)))
    assert len({job.job_id for job, _ in submissions}) == 1
    assert sum(created for _, created in submissions) == 1
    store = SQLiteExecutionStore(path)
    assert len(store.list_jobs()) == 1
    with pytest.raises(IdempotencyConflictError):
        store.create_job(request_data.model_copy(update={"payload": {}}))
    with pytest.raises(IdempotencyConflictError):
        store.create_job(request_data.model_copy(update={"kind": "audit"}))

    def compete(i: int) -> Lease | None:
        return ExecutionWorker(SQLiteExecutionStore(path), native_handlers(), str(i)).run_once()

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(item is not None for item in pool.map(compete, range(8))) == 1
    job, created = store.create_job(request_data)
    assert not created and job.status == ExecutionStatus.SUCCEEDED
    assert store.metrics(job.job_id).result_commits == 1


@pytest.mark.parametrize("fault", ["crash_after_claim", "crash_mid_execution"])
def test_crash_reclaim(tmp_path: Path, request_data: ExecutionRequest, fault: Fault) -> None:
    clock = Clock()
    store = SQLiteExecutionStore(tmp_path / "shared.sqlite3", clock_ns=clock)
    job, _ = store.create_job(request_data)
    with pytest.raises(InjectedCrash):
        ExecutionWorker(store, native_handlers(), "original").run_once(fault=fault)
    assert not store.list_artifacts(job.job_id)
    peer = ExecutionWorker(
        SQLiteExecutionStore(store.path, clock_ns=clock), native_handlers(), "peer"
    )
    assert peer.run_once() is None
    clock.now += store.lease_ttl_ns
    lease = peer.run_once()
    assert lease and lease.attempt_count == lease.fencing_token == 2
    metrics = store.metrics(job.job_id)
    assert metrics.result_commits == 1 and metrics.duplicate_commits == 0
    assert peer.run_once() is None


def test_stalled_worker_is_fenced(tmp_path: Path, request_data: ExecutionRequest) -> None:
    clock = Clock()
    store = SQLiteExecutionStore(tmp_path / "shared.sqlite3", clock_ns=clock)
    job, _ = store.create_job(request_data)
    stalled = threading.Event()
    resume = threading.Event()

    def stall(lease: Lease) -> None:
        assert lease.fencing_token == 1
        stalled.set()
        assert resume.wait(10)

    worker = ExecutionWorker(store, native_handlers(), "same-worker")
    with ThreadPoolExecutor(max_workers=1) as pool:
        zombie = pool.submit(worker.run_once, fault="stall_beyond_lease_ttl", stall=stall)
        try:
            assert stalled.wait(10)
            clock.now += store.lease_ttl_ns
            # Reusing the worker name proves that the epoch itself is checked.
            peer = store.claim("same-worker")
            assert peer and peer.fencing_token == 2
            with pytest.raises(StaleLeaseError):
                store.heartbeat(job.job_id, "same-worker", 1)
            with pytest.raises(StaleLeaseError):
                store.complete(
                    Lease(job.job_id, job.kind, "same-worker", 1, 1, 3, 0, clock.now),
                    {"wrong": True},
                )
            store.complete(peer, {"canonical": True})
            before = store.list_artifacts(job.job_id)
        finally:
            resume.set()
        with pytest.raises(StaleLeaseError):
            zombie.result(timeout=10)
    metrics = store.metrics(job.job_id)
    assert metrics.stale_commits_rejected == 2 and metrics.fenced_out == 3
    assert metrics.duplicate_commits == 0
    assert store.list_artifacts(job.job_id) == before
    assert len(before) == 1 and before[0].payload == {"canonical": True}


def test_heartbeat_expiry_and_attempt_budget(
    tmp_path: Path, request_data: ExecutionRequest
) -> None:
    clock = Clock()
    store = SQLiteExecutionStore(tmp_path / "db", clock_ns=clock, lease_ttl_ns=100, max_attempts=2)
    job, _ = store.create_job(request_data)
    lease = store.claim("one")
    assert lease
    clock.now += 90
    expiry = store.heartbeat(job.job_id, "one", lease.fencing_token)
    clock.now += 10
    assert store.claim("two") is None
    clock.now = expiry
    with pytest.raises(StaleLeaseError):
        store.heartbeat(job.job_id, "one", lease.fencing_token)
    with pytest.raises(StaleLeaseError):
        store.complete(lease, {"late": True})
    second = store.claim("two")
    assert second and second.fencing_token == 2
    clock.now = second.lease_expires_at_ns
    assert store.recover_incomplete() == 1
    assert store.claim("three") is None
    failed = store.get_job(job.job_id)
    assert failed and failed.status == ExecutionStatus.FAILED
    assert failed.error_code == "LEASE_ATTEMPTS_EXHAUSTED"
    assert store.metrics(job.job_id).attempt_count == 2
    assert not store.list_artifacts(job.job_id)


def test_ledger_failure_rolls_back_artifacts_and_status(
    tmp_path: Path, request_data: ExecutionRequest
) -> None:
    store = SQLiteExecutionStore(tmp_path / "db")
    job, _ = store.create_job(request_data)
    lease = store.claim("one")
    assert lease
    with closing(sqlite3.connect(store.path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        db.execute("""CREATE TRIGGER reject_publication BEFORE INSERT ON execution_commits
                      BEGIN SELECT RAISE(ABORT, 'fault'); END""")
        with pytest.raises(sqlite3.IntegrityError, match="fault"):
            store.complete(lease, {"partial": True}, trace=TraceRecorder("rollback").finish())
        current = store.get_job(job.job_id)
        assert current and current.status == ExecutionStatus.RUNNING
        assert not current.result_artifact_id and not store.list_artifacts(job.job_id)
        db.execute("DROP TRIGGER reject_publication")
    store.complete(lease, {"done": True})
    with pytest.raises(StaleLeaseError):
        store.complete(lease, {"duplicate": True})
    assert store.metrics(job.job_id).result_commits == 1


@pytest.mark.parametrize(("error", "expected"), [(PermanentError, 1), (ValueError, 3)])
def test_poison_pill(
    tmp_path: Path, request_data: ExecutionRequest, error: type[Exception], expected: int
) -> None:
    store = SQLiteExecutionStore(tmp_path / "db", max_attempts=3)

    def poison(
        payload: dict[str, Any],
        token: CancellationToken,
        trace: TraceRecorder,
        progress: ProgressCallback,
    ) -> None:
        raise error("poison")

    job, _ = store.create_job(request_data)
    worker = ExecutionWorker(store, {job.kind: poison}, "worker")
    for _ in range(expected):
        assert worker.run_once()
    assert worker.run_once() is None
    failed = store.get_job(job.job_id)
    assert (
        failed and failed.status == ExecutionStatus.FAILED and failed.error_code == error.__name__
    )
    metrics = store.metrics(job.job_id)
    assert metrics.attempt_count == expected and metrics.result_commits == 0
    assert [a.kind for a in store.list_artifacts(job.job_id)] == [
        ArtifactKind.ERROR,
        ArtifactKind.TRACE,
    ]


def test_automatic_heartbeat(tmp_path: Path, request_data: ExecutionRequest) -> None:
    store = SQLiteExecutionStore(tmp_path / "db", lease_ttl_ns=600_000_000)
    entered = threading.Event()
    release = threading.Event()

    def slow(
        payload: dict[str, Any],
        token: CancellationToken,
        trace: TraceRecorder,
        progress: ProgressCallback,
    ) -> dict[str, bool]:
        entered.set()
        assert release.wait(10)
        return {"done": True}

    manager = LocalExecutionManager(store, {request_data.kind: slow}, max_workers=1)
    try:
        job, _ = manager.submit(request_data)
        assert entered.wait(5)
        time.sleep(0.8)
        assert store.claim("contender") is None
    finally:
        release.set()
        manager.shutdown()
    assert store.metrics(job.job_id).result_commits == 1


@pytest.mark.parametrize("kind", ["compile", "allocation", "audit"])
def test_native_operations(tmp_path: Path, request_data: ExecutionRequest, kind: str) -> None:
    store = SQLiteExecutionStore(tmp_path / "db")
    job, _ = store.create_job(request_data.model_copy(update={"kind": kind}))
    assert ExecutionWorker(store, native_handlers(), "worker").run_once()
    current = store.get_job(job.job_id)
    assert current and current.result_artifact_id
    result = store.get_artifact(current.result_artifact_id)
    assert result and result.payload["status"] in {"valid", "satisfied"}
    if kind == "audit":
        assert result.payload["certificate"]["validation_passed"]


def test_process_kill_recovery(
    tmp_path: Path, request_data: ExecutionRequest, record_property: Callable[[str, object], None]
) -> None:
    store = SQLiteExecutionStore(tmp_path / "shared.sqlite3", lease_ttl_ns=1_200_000_000)
    job, _ = store.create_job(request_data)
    expected = evaluate_program(
        request_data.payload["program"],
        EvidenceSnapshot.model_validate(request_data.payload["evidence"]),
    ).model_dump(mode="json", exclude_none=True)
    expected_sha = hashlib.sha256(canonical_json(expected).encode()).hexdigest()
    root = Path(__file__).resolve().parents[3]
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        str(root / source)
        for source in (
            "packages/reqgraph-core/src",
            "packages/reqgraph-scenarios/src",
            "apps/server",
        )
    )
    flags = 0
    startup = None
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
    cmd = [
        sys.executable,
        "-m",
        "api.worker",
        "--db",
        str(store.path),
        "--worker-id",
        "victim",
        "--once",
        "--lease-ttl-ms",
        "1200",
        "--hold-before-commit",
    ]
    with subprocess.Popen(
        cmd, env=env, stdin=subprocess.PIPE, creationflags=flags, startupinfo=startup
    ) as proc:
        try:
            deadline = time.monotonic() + 30
            while True:
                current = store.get_job(job.job_id)
                assert proc.poll() is None and time.monotonic() < deadline
                if (
                    current
                    and current.status == ExecutionStatus.RUNNING
                    and current.progress >= 0.98
                    and (store.metrics(job.job_id).lease_expires_at_ns or 0)
                    > (store.metrics(job.job_id).claimed_at_ns or 0) + store.lease_ttl_ns
                ):
                    break
                time.sleep(0.01)
            crash_ns = time.monotonic_ns()
            proc.kill()
            assert proc.wait(timeout=10) != 0
        finally:
            if proc.poll() is None:
                proc.kill()
    assert not store.list_artifacts(job.job_id)
    replay, created = store.create_job(request_data)
    assert replay.job_id == job.job_id and not created
    peer = ExecutionWorker(SQLiteExecutionStore(store.path), native_handlers(), "recovery")
    deadline = time.monotonic() + 10
    while (lease := peer.run_once()) is None:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    completed_ns = time.monotonic_ns()
    assert lease.fencing_token == lease.attempt_count == 2
    metrics = store.metrics(job.job_id)
    assert metrics.result_commits == 1 and metrics.duplicate_commits == 0
    assert metrics.result_sha256 == expected_sha
    assert (
        metrics.completed_at_ns
        and crash_ns < lease.claimed_at_ns <= metrics.completed_at_ns <= completed_ns
    )
    terminal = store.get_job(job.job_id)
    assert terminal and terminal.status == ExecutionStatus.SUCCEEDED
    with closing(sqlite3.connect(store.path)) as db:
        rows = db.execute(
            """SELECT payload_json FROM execution_commits JOIN execution_artifacts
                           USING(artifact_id, job_id) WHERE job_id=? AND fencing_token=2""",
            (job.job_id,),
        ).fetchall()
        assert len(rows) == 1 and hashlib.sha256(rows[0][0].encode()).hexdigest() == expected_sha
    timings = {
        "crash_to_reclaim_ms": (lease.claimed_at_ns - crash_ns) / 1e6,
        "crash_to_completion_mttr_ms": (completed_ns - crash_ns) / 1e6,
    }
    for name, ms in timings.items():
        record_property(name, ms)
    print(json.dumps(timings))


def test_remote_cancel_racing_completion(tmp_path: Path, request_data: ExecutionRequest) -> None:
    store = SQLiteExecutionStore(tmp_path / "db")
    peer = SQLiteExecutionStore(store.path)
    job, _ = store.create_job(request_data)
    lease = store.claim("owner")
    assert lease
    peer.cancel(job.job_id)
    store.complete(lease, {"discard": True})
    cancelled = store.get_job(job.job_id)
    assert cancelled and cancelled.status == ExecutionStatus.CANCELLED
    assert store.metrics(job.job_id).result_commits == 0
    assert not store.list_artifacts(job.job_id)
    assert peer.claim("peer") is None


def test_milestone_e_upgrade(tmp_path: Path, request_data: ExecutionRequest) -> None:
    path = tmp_path / "old.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE execution_jobs (
                job_id TEXT PRIMARY KEY, kind TEXT, status TEXT, request_json TEXT,
                metadata_json TEXT DEFAULT '{}', idempotency_key TEXT UNIQUE,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                started_at TEXT, finished_at TEXT, cancel_requested INTEGER DEFAULT 0,
                progress REAL DEFAULT 0, message TEXT, trace_id TEXT, result_artifact_id TEXT,
                error_code TEXT, error_message TEXT
            );
            CREATE TABLE execution_artifacts (
                artifact_id TEXT PRIMARY KEY, job_id TEXT, kind TEXT, content_type TEXT,
                payload_json TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, byte_size INTEGER
            );
            INSERT INTO execution_jobs(job_id,kind,status,request_json)
                VALUES ('partial','evaluate','running','{}');
            INSERT INTO execution_artifacts(artifact_id,job_id,kind,payload_json)
                VALUES ('old','partial','result','{}');
        """)
        db.execute(
            """INSERT INTO execution_jobs(job_id,kind,status,request_json,idempotency_key)
                      VALUES ('pending','evaluate','queued',?,?)""",
            (json.dumps(request_data.payload), request_data.idempotency_key),
        )
        db.commit()
    store = SQLiteExecutionStore(path)
    partial = store.get_job("partial")
    assert partial and partial.error_code == "LEGACY_PARTIAL_COMMIT"
    replay, created = store.create_job(request_data)
    assert replay.job_id == "pending" and not created
    with pytest.raises(IdempotencyConflictError):
        store.create_job(request_data.model_copy(update={"payload": {}}))
    lease = ExecutionWorker(store, native_handlers(), "peer").run_once()
    assert lease and lease.job_id == "pending"
    assert store.metrics("pending").result_commits == 1
    assert store.claim("peer") is None
