from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable, Iterator, Literal, Protocol

from pydantic import BaseModel, Field

from reqgraph.canonical import semantic_fingerprint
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
    return datetime.now(timezone.utc)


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


class SQLiteExecutionStore:
    """Small durable execution store with no framework dependency."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.RLock()
        self._initialize()
        self.recover_incomplete()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            yield connection
        except Exception:
            connection.rollback()
            raise
        else:
            connection.commit()
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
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
                );
                CREATE INDEX IF NOT EXISTS execution_jobs_status_idx
                    ON execution_jobs(status, created_at);
                CREATE TABLE IF NOT EXISTS execution_artifacts (
                    artifact_id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    byte_size INTEGER NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES execution_jobs(job_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS execution_artifacts_job_idx
                    ON execution_artifacts(job_id, created_at);
                """
            )

    def recover_incomplete(self) -> int:
        now = _utcnow().isoformat()
        with self._write_lock, self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE execution_jobs
                   SET status = ?, updated_at = ?, finished_at = ?,
                       error_code = ?, error_message = ?
                 WHERE status IN (?, ?)
                """,
                (
                    ExecutionStatus.FAILED.value,
                    now,
                    now,
                    "RUNTIME_RESTARTED",
                    "The local runtime restarted before execution completed.",
                    ExecutionStatus.QUEUED.value,
                    ExecutionStatus.RUNNING.value,
                ),
            )
            return cursor.rowcount

    def create_job(self, request: ExecutionRequest) -> tuple[ExecutionJob, bool]:
        if request.idempotency_key:
            existing = self.find_by_idempotency_key(request.idempotency_key)
            if existing is not None:
                return existing, False
        now = _utcnow()
        job_id = f"job_{uuid.uuid4().hex}"
        with self._write_lock, self._connect() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO execution_jobs (
                        job_id, kind, status, request_json, metadata_json, idempotency_key,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        job_id,
                        request.kind,
                        ExecutionStatus.QUEUED.value,
                        json.dumps(request.payload, separators=(",", ":"), default=str),
                        json.dumps(request.metadata, separators=(",", ":"), default=str),
                        request.idempotency_key,
                        now.isoformat(),
                        now.isoformat(),
                    ),
                )
            except sqlite3.IntegrityError:
                if request.idempotency_key:
                    existing = self.find_by_idempotency_key(request.idempotency_key)
                    if existing is not None:
                        return existing, False
                raise
        job = self.get_job(job_id)
        assert job is not None
        return job, True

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
        return json.loads(row["request_json"])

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

    def update_job(self, job_id: str, **fields: Any) -> ExecutionJob:
        allowed = {
            "status",
            "started_at",
            "finished_at",
            "cancel_requested",
            "progress",
            "message",
            "trace_id",
            "result_artifact_id",
            "error_code",
            "error_message",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Unsupported job fields: {sorted(unknown)}")
        fields["updated_at"] = _utcnow()
        assignments: list[str] = []
        values: list[Any] = []
        for name, value in fields.items():
            assignments.append(f"{name} = ?")
            if isinstance(value, StrEnum):
                value = value.value
            if isinstance(value, datetime):
                value = value.isoformat()
            if isinstance(value, bool):
                value = int(value)
            values.append(value)
        values.append(job_id)
        with self._write_lock, self._connect() as connection:
            cursor = connection.execute(
                f"UPDATE execution_jobs SET {', '.join(assignments)} WHERE job_id = ?",
                values,
            )
            if cursor.rowcount != 1:
                raise KeyError(job_id)
        job = self.get_job(job_id)
        assert job is not None
        return job

    def put_artifact(
        self,
        job_id: str,
        kind: ArtifactKind,
        payload: dict[str, Any],
        *,
        content_type: str = "application/json",
        max_bytes: int = 10_000_000,
    ) -> ExecutionArtifact:
        encoded = json.dumps(payload, separators=(",", ":"), default=str).encode("utf-8")
        if len(encoded) > max_bytes:
            raise ValueError(f"Artifact exceeds {max_bytes} bytes.")
        artifact_id = f"artifact_{uuid.uuid4().hex}"
        created_at = _utcnow()
        with self._write_lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO execution_artifacts (
                    artifact_id, job_id, kind, content_type, payload_json, created_at, byte_size
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    artifact_id,
                    job_id,
                    kind.value,
                    content_type,
                    encoded.decode("utf-8"),
                    created_at.isoformat(),
                    len(encoded),
                ),
            )
        data = {
            "artifact_id": artifact_id,
            "job_id": job_id,
            "kind": kind,
            "content_type": content_type,
            "payload": payload,
            "created_at": created_at,
            "byte_size": len(encoded),
        }
        return ExecutionArtifact(
            **data,
            semantic_fingerprint=semantic_fingerprint(data),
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


class LocalExecutionManager:
    """Bounded local worker pool with durable state and cooperative cancellation."""

    def __init__(
        self,
        store: SQLiteExecutionStore,
        handlers: dict[str, ExecutionHandler] | None = None,
        *,
        max_workers: int = 2,
        max_artifact_bytes: int = 10_000_000,
    ) -> None:
        self.store = store
        self.handlers = dict(handlers or {})
        self.max_artifact_bytes = max_artifact_bytes
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="reqgraph")
        self._tokens: dict[str, CancellationToken] = {}
        self._futures: dict[str, Future[None]] = {}
        self._lock = threading.RLock()

    def register(self, kind: str, handler: ExecutionHandler) -> None:
        with self._lock:
            self.handlers[kind] = handler

    def submit(self, request: ExecutionRequest) -> tuple[ExecutionJob, bool]:
        if request.kind not in self.handlers:
            raise ValueError(f"No execution handler is registered for {request.kind!r}.")
        job, created = self.store.create_job(request)
        if not created:
            return job, False
        token = CancellationToken()
        with self._lock:
            self._tokens[job.job_id] = token
            self._futures[job.job_id] = self._executor.submit(self._execute, job.job_id, token)
        return job, True

    def _execute(self, job_id: str, token: CancellationToken) -> None:
        job = self.store.get_job(job_id)
        if job is None:
            return
        if job.cancel_requested or token.is_cancelled:
            self.store.update_job(
                job_id,
                status=ExecutionStatus.CANCELLED,
                finished_at=_utcnow(),
                progress=1.0,
                message="Cancelled before execution started.",
            )
            return
        trace = TraceRecorder("runtime.execution", attributes={"job_id": job_id, "kind": job.kind})
        self.store.update_job(
            job_id,
            status=ExecutionStatus.RUNNING,
            started_at=_utcnow(),
            progress=0.01,
            trace_id=trace.trace_id,
            message="Execution started.",
        )

        def progress(value: float, message: str | None = None) -> None:
            token.raise_if_cancelled()
            self.store.update_job(
                job_id,
                progress=max(0.0, min(float(value), 0.99)),
                message=message,
            )

        try:
            handler = self.handlers[job.kind]
            result = handler(self.store.request_payload(job_id), token, trace, progress)
            token.raise_if_cancelled()
            result_payload = _json_value(result)
            if not isinstance(result_payload, dict):
                result_payload = {"value": result_payload}
            result_artifact = self.store.put_artifact(
                job_id,
                ArtifactKind.RESULT,
                result_payload,
                max_bytes=self.max_artifact_bytes,
            )
            result_trace = getattr(result, "trace_bundle", None)
            bundle = result_trace if isinstance(result_trace, TraceBundle) else trace.finish()
            self.store.put_artifact(
                job_id,
                ArtifactKind.TRACE,
                bundle.model_dump(mode="json", exclude_none=True),
                max_bytes=self.max_artifact_bytes,
            )
            self.store.update_job(
                job_id,
                status=ExecutionStatus.SUCCEEDED,
                finished_at=_utcnow(),
                progress=1.0,
                message="Execution completed.",
                result_artifact_id=result_artifact.artifact_id,
                trace_id=bundle.trace_id,
            )
        except ExecutionCancelled as exc:
            bundle = trace.finish(SpanStatus.CANCELLED)
            self.store.put_artifact(
                job_id,
                ArtifactKind.TRACE,
                bundle.model_dump(mode="json", exclude_none=True),
                max_bytes=self.max_artifact_bytes,
            )
            self.store.update_job(
                job_id,
                status=ExecutionStatus.CANCELLED,
                finished_at=_utcnow(),
                progress=1.0,
                message=str(exc),
                trace_id=bundle.trace_id,
            )
        except Exception as exc:  # execution failures are persisted, not leaked from worker threads
            bundle = trace.finish(SpanStatus.ERROR)
            error_payload = {
                "error_code": type(exc).__name__,
                "message": str(exc),
                "trace_id": bundle.trace_id,
            }
            self.store.put_artifact(
                job_id,
                ArtifactKind.ERROR,
                error_payload,
                max_bytes=self.max_artifact_bytes,
            )
            self.store.put_artifact(
                job_id,
                ArtifactKind.TRACE,
                bundle.model_dump(mode="json", exclude_none=True),
                max_bytes=self.max_artifact_bytes,
            )
            self.store.update_job(
                job_id,
                status=ExecutionStatus.FAILED,
                finished_at=_utcnow(),
                progress=1.0,
                message="Execution failed.",
                error_code=type(exc).__name__,
                error_message=str(exc),
                trace_id=bundle.trace_id,
            )
        finally:
            with self._lock:
                self._tokens.pop(job_id, None)
                self._futures.pop(job_id, None)

    def cancel(self, job_id: str) -> ExecutionJob:
        job = self.store.get_job(job_id)
        if job is None:
            raise KeyError(job_id)
        if job.status in {ExecutionStatus.SUCCEEDED, ExecutionStatus.FAILED, ExecutionStatus.CANCELLED}:
            return job
        self.store.update_job(job_id, cancel_requested=True, message="Cancellation requested.")
        with self._lock:
            token = self._tokens.get(job_id)
            future = self._futures.get(job_id)
            if token is not None:
                token.cancel()
            if future is not None and future.cancel():
                return self.store.update_job(
                    job_id,
                    status=ExecutionStatus.CANCELLED,
                    finished_at=_utcnow(),
                    progress=1.0,
                    message="Cancelled while queued.",
                )
        current = self.store.get_job(job_id)
        assert current is not None
        return current

    def shutdown(self, *, wait: bool = True) -> None:
        self._executor.shutdown(wait=wait, cancel_futures=not wait)
