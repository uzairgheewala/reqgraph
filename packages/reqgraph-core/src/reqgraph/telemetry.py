from __future__ import annotations

import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Iterator, Literal

from pydantic import Field

from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, FrozenModel


class PipelineStage(StrEnum):
    INPUT = "input"
    COMPILE_BASE = "compile.base"
    RESOLVE_POLICY = "policy.resolve"
    APPLY_EXCEPTIONS = "exceptions.apply"
    COMPILE_EFFECTIVE = "compile.effective"
    BUILD_ELIGIBILITY = "eligibility.build"
    BUILD_ALLOCATION = "allocation.build"
    SOLVE = "solver.solve"
    VALIDATE = "solution.validate"
    BUILD_CONTRIBUTIONS = "contributions.build"
    BUILD_EXPLANATION = "explanation.build"
    BUILD_CERTIFICATE = "certificate.build"
    SERIALIZE = "serialize"
    COMPLETE = "complete"


class SpanStatus(StrEnum):
    OK = "ok"
    ERROR = "error"
    CANCELLED = "cancelled"


class TraceEvent(FrozenModel):
    sequence: int = Field(ge=1)
    timestamp: datetime
    offset_ms: float = Field(ge=0)
    stage: str
    event: str
    attributes: dict[str, Any] = Field(default_factory=dict)


class StageMetric(FrozenModel):
    stage: str
    invocation: int = Field(ge=1)
    status: SpanStatus
    started_offset_ms: float = Field(ge=0)
    duration_ms: float = Field(ge=0)
    attributes: dict[str, Any] = Field(default_factory=dict)


class TraceBundle(FrozenModel):
    schema_version: Literal["trace-bundle.v1"] = "trace-bundle.v1"
    trace_id: str
    operation: str
    started_at: datetime
    ended_at: datetime
    duration_ms: float = Field(ge=0)
    status: SpanStatus
    stages: tuple[StageMetric, ...]
    events: tuple[TraceEvent, ...]
    diagnostics: tuple[Diagnostic, ...] = ()
    attributes: dict[str, Any] = Field(default_factory=dict)
    semantic_fingerprint: str


class ExecutionCancelled(RuntimeError):
    """Raised at a cooperative cancellation boundary."""


class CancellationToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()

    def raise_if_cancelled(self) -> None:
        if self.is_cancelled:
            raise ExecutionCancelled("Execution was cancelled.")


class TraceRecorder:
    """Thread-safe, dependency-free structured tracing for one execution."""

    def __init__(
        self,
        operation: str,
        *,
        trace_id: str | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> None:
        self.operation = operation
        self.trace_id = trace_id or uuid.uuid4().hex
        self.attributes = dict(attributes or {})
        self._started_wall = datetime.now(timezone.utc)
        self._started_perf = time.perf_counter()
        self._ended_wall: datetime | None = None
        self._ended_perf: float | None = None
        self._status = SpanStatus.OK
        self._events: list[TraceEvent] = []
        self._stages: list[StageMetric] = []
        self._diagnostics: list[Diagnostic] = []
        self._stage_counts: dict[str, int] = {}
        self._lock = threading.RLock()
        self._bundle: TraceBundle | None = None

    def _offset_ms(self) -> float:
        return max(0.0, (time.perf_counter() - self._started_perf) * 1000.0)

    def event(self, stage: str, event: str, **attributes: Any) -> None:
        with self._lock:
            if self._bundle is not None:
                return
            self._events.append(
                TraceEvent(
                    sequence=len(self._events) + 1,
                    timestamp=datetime.now(timezone.utc),
                    offset_ms=self._offset_ms(),
                    stage=stage,
                    event=event,
                    attributes=attributes,
                )
            )

    def diagnostic(self, diagnostic: Diagnostic) -> None:
        with self._lock:
            if self._bundle is not None:
                return
            self._diagnostics.append(diagnostic)

    @contextmanager
    def span(self, stage: str, **attributes: Any) -> Iterator[None]:
        with self._lock:
            invocation = self._stage_counts.get(stage, 0) + 1
            self._stage_counts[stage] = invocation
        started = self._offset_ms()
        status = SpanStatus.OK
        self.event(stage, "started", invocation=invocation, **attributes)
        try:
            yield
        except ExecutionCancelled:
            status = SpanStatus.CANCELLED
            self._status = SpanStatus.CANCELLED
            self.event(stage, "cancelled", invocation=invocation)
            raise
        except Exception as exc:
            status = SpanStatus.ERROR
            self._status = SpanStatus.ERROR
            self.event(
                stage,
                "failed",
                invocation=invocation,
                exception_type=type(exc).__name__,
                message=str(exc),
            )
            raise
        finally:
            duration = max(0.0, self._offset_ms() - started)
            with self._lock:
                self._stages.append(
                    StageMetric(
                        stage=stage,
                        invocation=invocation,
                        status=status,
                        started_offset_ms=started,
                        duration_ms=duration,
                        attributes=attributes,
                    )
                )
            if status == SpanStatus.OK:
                self.event(stage, "completed", invocation=invocation, duration_ms=duration)

    def finish(self, status: SpanStatus | None = None, **attributes: Any) -> TraceBundle:
        with self._lock:
            if self._bundle is not None:
                return self._bundle
            if status is not None:
                self._status = status
            self.attributes.update(attributes)
            if self._ended_wall is None:
                self._ended_wall = datetime.now(timezone.utc)
                self._ended_perf = time.perf_counter()
                self.event(PipelineStage.COMPLETE.value, "completed", status=self._status.value)
            ended_wall = self._ended_wall
            ended_perf = self._ended_perf
            assert ended_wall is not None and ended_perf is not None
            duration = max(0.0, (ended_perf - self._started_perf) * 1000.0)
            payload = {
                "trace_id": self.trace_id,
                "operation": self.operation,
                "started_at": self._started_wall,
                "ended_at": ended_wall,
                "duration_ms": duration,
                "status": self._status,
                "stages": self._stages,
                "events": self._events,
                "diagnostics": self._diagnostics,
                "attributes": self.attributes,
            }
            self._bundle = TraceBundle(
                trace_id=self.trace_id,
                operation=self.operation,
                started_at=self._started_wall,
                ended_at=ended_wall,
                duration_ms=duration,
                status=self._status,
                stages=tuple(self._stages),
                events=tuple(self._events),
                diagnostics=tuple(self._diagnostics),
                attributes=dict(self.attributes),
                semantic_fingerprint=semantic_fingerprint(payload),
            )
            return self._bundle
