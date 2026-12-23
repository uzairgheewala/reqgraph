from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from reqgraph.canonical import canonical_json, semantic_fingerprint
from reqgraph.common import FrozenModel
from reqgraph.telemetry import (
    CancellationToken,
    ExecutionCancelled,
    SpanStatus,
    TraceBundle,
    TraceRecorder,
)


class ExecutionStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ArtifactKind(StrEnum):
    RESULT = "result"
    TRACE = "trace"
    ERROR = "error"
    LOG = "log"


class ExecutionRequest(FrozenModel):
    schema_version: Literal["execution-request.v1"] = "execution-request.v1"
    kind: str
    payload: dict[str, Any]
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExecutionJob(FrozenModel):
    schema_version: Literal["execution-job.v1"] = "execution-job.v1"
    job_id: str
    kind: str
    status: ExecutionStatus
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    cancel_requested: bool = False
    progress: float = Field(default=0.0, ge=0.0, le=1.0)
    message: str | None = None
    trace_id: str | None = None
    result_artifact_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    idempotency_key: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    semantic_fingerprint: str


class ExecutionArtifact(FrozenModel):
    schema_version: Literal["execution-artifact.v1"] = "execution-artifact.v1"
    artifact_id: str
    job_id: str
    kind: ArtifactKind
    content_type: str
    payload: dict[str, Any]
    created_at: datetime
    byte_size: int = Field(ge=0)
    semantic_fingerprint: str


class ProgressCallback(Protocol):
    def __call__(self, progress: float, message: str | None = None) -> None: ...


ExecutionHandler = Callable[
    [dict[str, Any], CancellationToken, TraceRecorder, ProgressCallback],
    Any,
]


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _json_value(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", exclude_none=True)
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_json_value(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "value"):
        return value.value
    return value


class IdempotencyConflictError(RuntimeError):
    """An existing key identifies a different operation or payload."""


class StaleLeaseError(RuntimeError):
    """The worker no longer owns a live lease for this job."""


class PermanentError(RuntimeError):
    """A handler failure that cannot be resolved by retrying."""


@dataclass(frozen=True)
class Lease:
    job_id: str
    kind: str
    worker_id: str
    fencing_token: int
    attempt_count: int
    max_attempts: int
    claimed_at_ns: int
    lease_expires_at_ns: int


@dataclass(frozen=True)
class JobMetrics:
    worker_id: str | None
    lease_expires_at_ns: int | None
    max_attempts: int
    attempt_count: int
    fencing_token: int
    claimed_at_ns: int | None
    completed_at_ns: int | None
    result_sha256: str | None
    result_commits: int
    duplicate_commits: int
    stale_commits_rejected: int
    fenced_out: int


def payload_sha256(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


class SQLiteExecutionStore:
    """One WAL database shared by workers on a single host."""

    def __init__(
        self,
        path: str | Path,
        *,
        lease_ttl_ns: int = 30_000_000_000,
        max_attempts: int = 3,
        clock_ns: Callable[[], int] = time.monotonic_ns,
    ) -> None:
        if lease_ttl_ns <= 0 or max_attempts <= 0:
            raise ValueError("Lease TTL and max_attempts must be positive.")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.clock_ns = clock_ns
        self.lease_ttl_ns = lease_ttl_ns
        self.max_attempts = max_attempts
        self.lock_errors = 0
        self._counter_lock = threading.Lock()
        self._initialize()

    @contextmanager
    def _connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, isolation_level=None, timeout=30)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA busy_timeout=30000")
            connection.execute("PRAGMA foreign_keys=ON")
            if write:
                connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except BaseException as exc:
            if isinstance(exc, sqlite3.Error) and getattr(exc, "sqlite_errorcode", 0) & 255 in (
                sqlite3.SQLITE_BUSY,
                sqlite3.SQLITE_LOCKED,
            ):
                with self._counter_lock:
                    self.lock_errors += 1
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        # Changing journal mode must precede the migration transaction. Two
        # first-openers can race the initial rollback-journal to WAL upgrade.
        with self._connect() as connection:
            deadline = time.monotonic() + 30
            while True:
                try:
                    if connection.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                        raise RuntimeError("Execution store requires SQLite WAL.")
                    break
                except sqlite3.OperationalError as exc:
                    if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.01)
        with self._connect(write=True) as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS execution_jobs (
                    job_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    status TEXT NOT NULL,
                    request_json TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    idempotency_key TEXT UNIQUE,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    cancel_requested INTEGER NOT NULL DEFAULT 0,
                    progress REAL NOT NULL DEFAULT 0,
                    message TEXT,
                    trace_id TEXT,
                    result_artifact_id TEXT,
                    error_code TEXT,
                    error_message TEXT
                )""")
            connection.execute("""
                CREATE INDEX IF NOT EXISTS execution_jobs_status_idx
                    ON execution_jobs(status, created_at)""")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS execution_artifacts (
                    artifact_id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    byte_size INTEGER NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES execution_jobs(job_id) ON DELETE CASCADE
                )""")
            connection.execute("""
                CREATE INDEX IF NOT EXISTS execution_artifacts_job_idx
                    ON execution_artifacts(job_id, created_at)""")
            # Upgrade Milestone E stores without invalidating queued or live work.
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(execution_jobs)")
            }
            legacy = "fencing_token" not in columns
            for name, definition in {
                "payload_sha256": "TEXT",
                "worker_id": "TEXT",
                "fencing_token": "INTEGER NOT NULL DEFAULT 0",
                "attempt_count": "INTEGER NOT NULL DEFAULT 0",
                "max_attempts": f"INTEGER NOT NULL DEFAULT {int(self.max_attempts)}",
                "claimed_at_ns": "INTEGER",
                "renewed_at_ns": "INTEGER",
                "lease_expires_at_ns": "INTEGER",
                "completed_at_ns": "INTEGER",
                "result_sha256": "TEXT",
                "stale_commits_rejected": "INTEGER NOT NULL DEFAULT 0",
                "fenced_out": "INTEGER NOT NULL DEFAULT 0",
            }.items():
                if name not in columns:
                    connection.execute(f"ALTER TABLE execution_jobs ADD COLUMN {name} {definition}")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS execution_expiry ON execution_jobs(status, lease_expires_at_ns)"
            )
            connection.execute(
                """CREATE TABLE IF NOT EXISTS execution_commits (
                    job_id TEXT PRIMARY KEY REFERENCES execution_jobs(job_id),
                    fencing_token INTEGER NOT NULL,
                    artifact_id TEXT NOT NULL UNIQUE REFERENCES execution_artifacts(artifact_id)
                )"""
            )

            if legacy:
                # The old writer could persist a result before the terminal update.
                # Preserve that evidence and never enqueue a second result over it.
                now = _utcnow().isoformat()
                connection.execute(
                    """UPDATE execution_jobs SET status='failed', error_code='LEGACY_PARTIAL_COMMIT',
                       error_message='Interrupted legacy publication requires review.',
                       updated_at=?, finished_at=?, progress=1
                       WHERE status IN ('queued', 'running') AND EXISTS (
                           SELECT 1 FROM execution_artifacts a WHERE a.job_id=execution_jobs.job_id
                       )""",
                    (now, now),
                )
                connection.execute(
                    """UPDATE execution_jobs SET status='cancelled', updated_at=?, finished_at=?, progress=1
                       WHERE status='queued' AND cancel_requested""",
                    (now, now),
                )

    def create_job(self, request: ExecutionRequest) -> tuple[ExecutionJob, bool]:
        encoded = canonical_json(request.payload)
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        with self._connect(write=True) as db:
            if request.idempotency_key is not None:
                row = db.execute(
                    "SELECT * FROM execution_jobs WHERE idempotency_key=?",
                    (request.idempotency_key,),
                ).fetchone()
                if row is not None:
                    previous = row["payload_sha256"] or payload_sha256(
                        json.loads(row["request_json"])
                    )
                    if row["kind"] != request.kind or previous != digest:
                        raise IdempotencyConflictError(
                            "Key already used for another operation or payload."
                        )
                    return self._row_to_job(row), False
            now = _utcnow().isoformat()
            row = db.execute(
                """INSERT INTO execution_jobs (
                   job_id, kind, status, request_json, metadata_json, idempotency_key,
                   created_at, updated_at, payload_sha256, max_attempts
                ) VALUES (?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?) RETURNING *""",
                (
                    f"job_{uuid.uuid4().hex}",
                    request.kind,
                    encoded,
                    canonical_json(request.metadata),
                    request.idempotency_key,
                    now,
                    now,
                    digest,
                    self.max_attempts,
                ),
            ).fetchone()
            return self._row_to_job(row), True

    def _reap(self, db: sqlite3.Connection, now: int) -> int:
        # A clock earlier than the last renewal also invalidates a lease after reboot.
        timestamp = _utcnow().isoformat()
        expired = """status='running' AND
                     (lease_expires_at_ns IS NULL OR lease_expires_at_ns<=? OR renewed_at_ns>?)"""
        terminal = db.execute(
            f"""UPDATE execution_jobs SET
                status=CASE WHEN cancel_requested THEN 'cancelled' ELSE 'failed' END,
                error_code=CASE WHEN NOT cancel_requested THEN 'LEASE_ATTEMPTS_EXHAUSTED' END,
                error_message=CASE WHEN NOT cancel_requested THEN
                    'Lease expired after ' || attempt_count || ' attempts.' END,
                updated_at=?, finished_at=?, completed_at_ns=?, progress=1, worker_id=NULL,
                lease_expires_at_ns=NULL
                WHERE {expired} AND (cancel_requested OR attempt_count>=max_attempts)""",
            (timestamp, timestamp, now, now, now),
        )
        queued = db.execute(
            f"""UPDATE execution_jobs SET status='queued', worker_id=NULL, lease_expires_at_ns=NULL,
                updated_at=?, message='Lease expired. Awaiting retry.', progress=0
                WHERE {expired}""",
            (timestamp, now, now),
        )
        return terminal.rowcount + queued.rowcount

    def recover_incomplete(self) -> int:
        with self._connect(write=True) as db:
            return self._reap(db, self.clock_ns())

    def claim(
        self, worker_id: str, *, kinds: tuple[str, ...] | None = None, job_id: str | None = None
    ) -> Lease | None:
        if not worker_id:
            raise ValueError("worker_id is required")
        criteria = ["status='queued'", "cancel_requested=0", "attempt_count<max_attempts"]
        args: list[str] = []
        if kinds is not None:
            criteria.append("kind IN (" + ",".join("?" for _ in kinds) + ")")
            args.extend(kinds)
        if job_id is not None:
            criteria.append("job_id=?")
            args.append(job_id)
        with self._connect(write=True) as db:
            now = self.clock_ns()
            self._reap(db, now)
            timestamp = _utcnow().isoformat()
            row = db.execute(
                f"""UPDATE execution_jobs SET status='running', worker_id=?,
                    attempt_count=attempt_count+1, fencing_token=fencing_token+1,
                    claimed_at_ns=?, renewed_at_ns=?, lease_expires_at_ns=?,
                    started_at=?, updated_at=?, progress=0.01, message='Execution started.',
                    trace_id=NULL, error_code=NULL, error_message=NULL
                    WHERE job_id=(SELECT job_id FROM execution_jobs
                        WHERE {" AND ".join(criteria)} ORDER BY created_at, rowid LIMIT 1)
                    RETURNING job_id,kind,worker_id,fencing_token,attempt_count,max_attempts,
                              claimed_at_ns,lease_expires_at_ns""",
                (worker_id, now, now, now + self.lease_ttl_ns, timestamp, timestamp, *args),
            ).fetchone()
            return Lease(**dict(row)) if row else None

    @contextmanager
    def _owned(
        self, job_id: str, worker_id: str, fencing_token: int, *, committing: bool = False
    ) -> Iterator[tuple[sqlite3.Connection, int, bool]]:
        # Test ownership after acquiring the write lock. Commit rejection counters
        # before raising, so the caller cannot roll them back.
        with self._connect(write=True) as db:
            now = self.clock_ns()
            row = db.execute(
                """SELECT cancel_requested FROM execution_jobs
                   WHERE job_id=? AND worker_id=? AND fencing_token=? AND status='running'
                   AND lease_expires_at_ns>? AND renewed_at_ns<=?""",
                (job_id, worker_id, fencing_token, now, now),
            ).fetchone()
            if row is not None:
                yield db, now, bool(row[0])
                return
            db.execute(
                """UPDATE execution_jobs SET fenced_out=fenced_out+1,
                   stale_commits_rejected=stale_commits_rejected+? WHERE job_id=?""",
                (int(committing), job_id),
            )
        raise StaleLeaseError(f"Lost lease for {job_id} at epoch {fencing_token}")

    def heartbeat(self, job_id: str, worker_id: str, fencing_token: int) -> int:
        with self._owned(job_id, worker_id, fencing_token) as (db, now, cancelled):
            if cancelled:
                raise ExecutionCancelled("Cancellation requested.")
            expires = now + self.lease_ttl_ns
            db.execute(
                """UPDATE execution_jobs SET renewed_at_ns=?, lease_expires_at_ns=?,
                          updated_at=? WHERE job_id=?""",
                (now, expires, _utcnow().isoformat(), job_id),
            )
            return expires

    def progress(self, lease: Lease, value: float, message: str | None, trace_id: str) -> None:
        with self._owned(lease.job_id, lease.worker_id, lease.fencing_token) as (db, _, cancelled):
            if cancelled:
                raise ExecutionCancelled("Cancellation requested.")
            db.execute(
                """UPDATE execution_jobs SET progress=?, message=?, trace_id=?, updated_at=?
                          WHERE job_id=?""",
                (
                    max(0.0, min(value, 0.99)),
                    message,
                    trace_id,
                    _utcnow().isoformat(),
                    lease.job_id,
                ),
            )

    def cancel(self, job_id: str) -> ExecutionJob:
        with self._connect(write=True) as db:
            now = _utcnow().isoformat()
            db.execute(
                """UPDATE execution_jobs SET cancel_requested=1, updated_at=?,
                          message='Cancellation requested.' WHERE job_id=? AND status IN ('running','queued')""",
                (now, job_id),
            )
            db.execute(
                """UPDATE execution_jobs SET status='cancelled', finished_at=?, completed_at_ns=?,
                          progress=1 WHERE job_id=? AND status='queued'""",
                (now, self.clock_ns(), job_id),
            )
            row = db.execute("SELECT * FROM execution_jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            return self._row_to_job(row)

    def metrics(self, job_id: str) -> JobMetrics:
        with self._connect() as db:
            row = db.execute(
                """SELECT worker_id, lease_expires_at_ns, max_attempts, attempt_count,
                          fencing_token, claimed_at_ns, completed_at_ns, result_sha256,
                          stale_commits_rejected, fenced_out,
                          (SELECT count(*) FROM execution_artifacts
                           WHERE job_id=? AND kind='result') AS result_commits
                   FROM execution_jobs WHERE job_id=?""",
                (job_id, job_id),
            ).fetchone()
            if row is None:
                raise KeyError(job_id)
            return JobMetrics(**dict(row), duplicate_commits=max(0, row["result_commits"] - 1))

    def _row_to_job(self, row: sqlite3.Row) -> ExecutionJob:
        payload = {
            "job_id": row["job_id"],
            "kind": row["kind"],
            "status": row["status"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "cancel_requested": bool(row["cancel_requested"]),
            "progress": row["progress"],
            "message": row["message"],
            "trace_id": row["trace_id"],
            "result_artifact_id": row["result_artifact_id"],
            "error_code": row["error_code"],
            "error_message": row["error_message"],
            "idempotency_key": row["idempotency_key"],
            "metadata": json.loads(row["metadata_json"]),
        }
        payload["semantic_fingerprint"] = semantic_fingerprint(payload)
        return ExecutionJob.model_validate(payload)

    def get_job(self, job_id: str) -> ExecutionJob | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM execution_jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
        return None if row is None else self._row_to_job(row)

    def find_by_idempotency_key(self, key: str) -> ExecutionJob | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM execution_jobs WHERE idempotency_key = ?",
                (key,),
            ).fetchone()
        return None if row is None else self._row_to_job(row)

    def request_payload(self, job_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT request_json FROM execution_jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
        if row is None:
            raise KeyError(job_id)
        payload: dict[str, Any] = json.loads(row["request_json"])
        return payload

    def list_jobs(
        self,
        *,
        status: ExecutionStatus | None = None,
        limit: int = 100,
    ) -> tuple[ExecutionJob, ...]:
        limit = max(1, min(limit, 1000))
        with self._connect() as connection:
            if status is None:
                rows = connection.execute(
                    "SELECT * FROM execution_jobs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM execution_jobs WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                    (status.value, limit),
                ).fetchall()
        return tuple(self._row_to_job(row) for row in rows)

    def complete(
        self,
        lease: Lease,
        payload: dict[str, Any],
        *,
        trace: TraceBundle | None = None,
        max_bytes: int = 10_000_000,
    ) -> None:
        self._finish(lease, ExecutionStatus.SUCCEEDED, payload, trace, max_bytes)

    def fail(self, lease: Lease, error: Exception, trace: TraceBundle, max_bytes: int) -> None:
        if isinstance(error, ExecutionCancelled):
            status = ExecutionStatus.CANCELLED
        elif isinstance(error, PermanentError) or lease.attempt_count >= lease.max_attempts:
            status = ExecutionStatus.FAILED
        else:
            status = ExecutionStatus.QUEUED
        self._finish(lease, status, None, trace, max_bytes, error)

    def _finish(
        self,
        lease: Lease,
        status: ExecutionStatus,
        payload: dict[str, Any] | None,
        trace: TraceBundle | None,
        max_bytes: int,
        error: Exception | None = None,
    ) -> None:
        artifacts: list[tuple[str, ArtifactKind, str, int]] = []
        result_id = digest = None
        trace_id = trace.trace_id if trace else None
        code = type(error).__name__ if error else None
        detail = str(error) if error else None

        def stage(kind: ArtifactKind, data: dict[str, Any]) -> None:
            encoded = canonical_json(data)
            raw = encoded.encode("utf-8")
            if len(raw) > max_bytes:
                if status == ExecutionStatus.SUCCEEDED:
                    raise PermanentError(f"Artifact exceeds {max_bytes} bytes.")
                # Even a tiny artifact limit must allow terminal failure.
                return
            artifacts.append((f"artifact_{uuid.uuid4().hex}", kind, encoded, len(raw)))

        if payload is not None:
            stage(ArtifactKind.RESULT, payload)
            result_id = artifacts[0][0]
            digest = hashlib.sha256(artifacts[0][2].encode("utf-8")).hexdigest()
        if status == ExecutionStatus.FAILED:
            stage(
                ArtifactKind.ERROR,
                {
                    "error_code": code,
                    "message": detail,
                    "trace_id": trace_id,
                    "attempt_count": lease.attempt_count,
                    "max_attempts": lease.max_attempts,
                },
            )
        if trace and status != ExecutionStatus.QUEUED:
            stage(ArtifactKind.TRACE, trace.model_dump(mode="json", exclude_none=True))

        with self._owned(lease.job_id, lease.worker_id, lease.fencing_token, committing=True) as (
            db,
            now,
            cancelled,
        ):
            if cancelled:
                status = ExecutionStatus.CANCELLED
                artifacts = [item for item in artifacts if item[1] == ArtifactKind.TRACE]
                result_id = digest = code = detail = None
            terminal = status != ExecutionStatus.QUEUED
            timestamp = _utcnow().isoformat()
            cursor = db.execute(
                """UPDATE execution_jobs SET status=?, updated_at=?, finished_at=?, completed_at_ns=?,
                   progress=?, message=?, result_artifact_id=?, result_sha256=?, trace_id=?,
                   error_code=?, error_message=?, worker_id=NULL, lease_expires_at_ns=NULL
                   WHERE job_id=? AND fencing_token=? AND status='running' AND worker_id=?
                   AND lease_expires_at_ns>?""",
                (
                    status.value,
                    timestamp,
                    timestamp if terminal else None,
                    now if terminal else None,
                    float(terminal),
                    status.value,
                    result_id,
                    digest,
                    trace_id,
                    code,
                    detail,
                    lease.job_id,
                    lease.fencing_token,
                    lease.worker_id,
                    now,
                ),
            )
            if cursor.rowcount != 1:
                raise StaleLeaseError(lease.job_id)
            for artifact_id, kind, encoded, size in artifacts:
                db.execute(
                    """INSERT INTO execution_artifacts
                       (artifact_id,job_id,kind,content_type,payload_json,created_at,byte_size)
                       VALUES (?,?,?,'application/json',?,?,?)""",
                    (artifact_id, lease.job_id, kind.value, encoded, timestamp, size),
                )
            if result_id:
                db.execute(
                    "INSERT INTO execution_commits(job_id,fencing_token,artifact_id) VALUES (?,?,?)",
                    (lease.job_id, lease.fencing_token, result_id),
                )

    def list_artifacts(self, job_id: str) -> tuple[ExecutionArtifact, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM execution_artifacts WHERE job_id = ? ORDER BY created_at",
                (job_id,),
            ).fetchall()
        artifacts: list[ExecutionArtifact] = []
        for row in rows:
            data = {
                "artifact_id": row["artifact_id"],
                "job_id": row["job_id"],
                "kind": row["kind"],
                "content_type": row["content_type"],
                "payload": json.loads(row["payload_json"]),
                "created_at": row["created_at"],
                "byte_size": row["byte_size"],
            }
            artifacts.append(
                ExecutionArtifact(
                    **data,
                    semantic_fingerprint=semantic_fingerprint(data),
                )
            )
        return tuple(artifacts)

    def get_artifact(self, artifact_id: str) -> ExecutionArtifact | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM execution_artifacts WHERE artifact_id = ?",
                (artifact_id,),
            ).fetchone()
        if row is None:
            return None
        data = {
            "artifact_id": row["artifact_id"],
            "job_id": row["job_id"],
            "kind": row["kind"],
            "content_type": row["content_type"],
            "payload": json.loads(row["payload_json"]),
            "created_at": row["created_at"],
            "byte_size": row["byte_size"],
        }
        return ExecutionArtifact(**data, semantic_fingerprint=semantic_fingerprint(data))


Fault = Literal["crash_after_claim", "crash_mid_execution", "stall_beyond_lease_ttl"]


class InjectedCrash(RuntimeError):
    """Leave the job running without committing or renewing its lease."""


class ExecutionWorker:
    """Pull one supported job at a time. Only the final publication is exactly once."""

    def __init__(
        self,
        store: SQLiteExecutionStore,
        handlers: dict[str, ExecutionHandler],
        worker_id: str,
        *,
        max_artifact_bytes: int = 10_000_000,
    ) -> None:
        self.store = store
        self.handlers = handlers
        self.worker_id = worker_id
        self.max_artifact_bytes = max_artifact_bytes
        self.token = CancellationToken()
        self.active: tuple[Lease, CancellationToken] | None = None

    def _renew(self, lease: Lease, stop: threading.Event) -> None:
        while not stop.wait(max(0.001, self.store.lease_ttl_ns / 3_000_000_000)):
            try:
                self.store.heartbeat(lease.job_id, lease.worker_id, lease.fencing_token)
            except (StaleLeaseError, ExecutionCancelled):
                self.token.cancel()
                return

    def run_once(
        self,
        *,
        job_id: str | None = None,
        fault: Fault | None = None,
        stall: Callable[[Lease], None] | None = None,
    ) -> Lease | None:
        lease = self.store.claim(self.worker_id, kinds=tuple(self.handlers), job_id=job_id)
        if lease is None:
            return None
        if fault == "crash_after_claim":
            raise InjectedCrash(fault)
        self.token = CancellationToken()
        self.active = (lease, self.token)
        stop = threading.Event()
        renewer = threading.Thread(target=self._renew, args=(lease, stop), daemon=True)
        renewer.start()
        try:
            self._execute(lease, stop, fault, stall)
        finally:
            stop.set()
            renewer.join()
            self.active = None
        return lease

    def _execute(
        self,
        lease: Lease,
        stop: threading.Event,
        fault: Fault | None,
        stall: Callable[[Lease], None] | None,
    ) -> None:
        trace = TraceRecorder(
            "runtime.execution", attributes={"job_id": lease.job_id, "kind": lease.kind}
        )

        def progress(progress: float, message: str | None = None) -> None:
            self.token.raise_if_cancelled()
            self.store.progress(lease, progress, message, trace.trace_id)
            if fault == "crash_mid_execution" and progress >= 0.15:
                raise InjectedCrash(fault)

        try:
            result = self.handlers[lease.kind](
                self.store.request_payload(lease.job_id), self.token, trace, progress
            )
            self.token.raise_if_cancelled()
            if fault == "crash_mid_execution":
                raise InjectedCrash(fault)
            payload = _json_value(result)
            if not isinstance(payload, dict):
                payload = {"value": payload}
            bundle = getattr(result, "trace_bundle", None)
            if not isinstance(bundle, TraceBundle):
                bundle = trace.finish()
            if fault == "stall_beyond_lease_ttl":
                stop.set()
                if stall:
                    stall(lease)
                else:
                    time.sleep(self.store.lease_ttl_ns / 1_000_000_000 + 0.05)
            self.store.complete(lease, payload, trace=bundle, max_bytes=self.max_artifact_bytes)
        except (InjectedCrash, StaleLeaseError):
            raise
        except Exception as exc:
            state = (
                SpanStatus.CANCELLED if isinstance(exc, ExecutionCancelled) else SpanStatus.ERROR
            )
            self.store.fail(lease, exc, trace.finish(state), self.max_artifact_bytes)

    def run_forever(self, stop: threading.Event, *, poll_seconds: float = 0.1) -> None:
        while not stop.is_set():
            try:
                if self.run_once() is None:
                    stop.wait(poll_seconds)
            except StaleLeaseError:
                continue


class LocalExecutionManager:
    """Bounded threads consume the durable queue, including work left by a dead peer."""

    def __init__(
        self,
        store: SQLiteExecutionStore,
        handlers: dict[str, ExecutionHandler] | None = None,
        *,
        max_workers: int = 2,
        max_artifact_bytes: int = 10_000_000,
    ) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be positive")
        self.store = store
        self.handlers = dict(handlers or {})
        self.max_artifact_bytes = max_artifact_bytes
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._drain = False
        self._workers = [
            ExecutionWorker(
                store, self.handlers, uuid.uuid4().hex, max_artifact_bytes=max_artifact_bytes
            )
            for _ in range(max_workers)
        ]
        self._threads = [
            threading.Thread(target=self._loop, args=(worker,), daemon=True, name=f"reqgraph-{i}")
            for i, worker in enumerate(self._workers)
        ]
        for thread in self._threads:
            thread.start()

    def _loop(self, worker: ExecutionWorker) -> None:
        while not self._stop.is_set() or self._drain:
            self._wake.clear()
            try:
                if worker.run_once() is not None:
                    continue
            except StaleLeaseError:
                continue
            if self._stop.is_set():
                break
            self._wake.wait(max(0.01, min(0.25, self.store.lease_ttl_ns / 2_000_000_000)))

    def register(self, kind: str, handler: ExecutionHandler) -> None:
        with self._lock:
            self.handlers[kind] = handler
            self._wake.set()

    def submit(self, request: ExecutionRequest) -> tuple[ExecutionJob, bool]:
        if self._stop.is_set():
            raise RuntimeError("Execution manager is shut down.")
        if request.kind not in self.handlers:
            if request.idempotency_key:
                existing = self.store.find_by_idempotency_key(request.idempotency_key)
                if existing is not None:
                    # A peer may own the handler. Replay still needs the digest guard.
                    return self.store.create_job(request)
            raise ValueError(f"No execution handler is registered for {request.kind!r}.")
        job, created = self.store.create_job(request)
        if created:
            self._wake.set()
        return job, created

    def cancel(self, job_id: str) -> ExecutionJob:
        job = self.store.cancel(job_id)
        for worker in self._workers:
            active = worker.active
            if active and active[0].job_id == job_id:
                active[1].cancel()
        return job

    def shutdown(self, *, wait: bool = True) -> None:
        self._drain = wait
        self._stop.set()
        self._wake.set()
        if wait:
            for thread in self._threads:
                thread.join()
