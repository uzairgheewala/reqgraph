from __future__ import annotations

import math
import platform
import statistics
import sys
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from reqgraph.allocation import ObjectiveProfile, SolveLimits, SolverBackendName
from reqgraph.audit import run_audit
from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import FrozenModel, SemanticId
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.exceptions import ExceptionSetVersion
from reqgraph.policies import AcademicPolicySet, PolicyStack
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.telemetry import TraceBundle, TraceRecorder
from reqgraph.temporal import TemporalContext
from reqgraph.version import __version__


class RegressionStatus(StrEnum):
    IMPROVED = "improved"
    STABLE = "stable"
    REGRESSED = "regressed"
    MISSING = "missing"


class BenchmarkCase(FrozenModel):
    case_id: SemanticId
    title: str
    program: RequirementProgramVersion
    evidence: EvidenceSnapshot
    policies: AcademicPolicySet = AcademicPolicySet()
    policy_stack: PolicyStack | None = None
    exceptions: ExceptionSetVersion = ExceptionSetVersion()
    context: TemporalContext = TemporalContext()
    backend: SolverBackendName = SolverBackendName.AUTO
    objective: ObjectiveProfile = ObjectiveProfile()
    limits: SolveLimits = SolveLimits()
    tags: frozenset[str] = frozenset()


class BenchmarkSample(FrozenModel):
    iteration: int = Field(ge=1)
    duration_ms: float = Field(ge=0)
    stage_duration_ms: dict[str, float]
    audit_status: str
    backend_selected: str | None = None
    trace_id: str
    semantic_fingerprint: str | None = None


class DistributionSummary(FrozenModel):
    count: int = Field(ge=0)
    minimum_ms: float = Field(ge=0)
    median_ms: float = Field(ge=0)
    mean_ms: float = Field(ge=0)
    p95_ms: float = Field(ge=0)
    maximum_ms: float = Field(ge=0)
    stdev_ms: float = Field(ge=0)


class BenchmarkCaseResult(FrozenModel):
    case_id: SemanticId
    title: str
    backend: SolverBackendName
    warmup_iterations: int = Field(ge=0)
    measured_iterations: int = Field(ge=1)
    total: DistributionSummary
    stages: dict[str, DistributionSummary]
    samples: tuple[BenchmarkSample, ...]
    last_trace: TraceBundle
    tags: frozenset[str]
    semantic_fingerprint: str


class BenchmarkEnvironment(FrozenModel):
    python: str
    implementation: str
    platform: str
    machine: str
    processor: str
    reqgraph_version: str


class BenchmarkReport(FrozenModel):
    schema_version: Literal["benchmark-report.v1"] = "benchmark-report.v1"
    report_id: str
    created_at: datetime
    suite_name: str
    environment: BenchmarkEnvironment
    cases: tuple[BenchmarkCaseResult, ...]
    metadata: dict[str, Any] = Field(default_factory=dict)
    semantic_fingerprint: str


class BenchmarkRegression(FrozenModel):
    case_id: str
    stage: str
    baseline_ms: float | None = None
    candidate_ms: float | None = None
    change_percent: float | None = None
    status: RegressionStatus
    threshold_percent: float


class BenchmarkComparison(FrozenModel):
    schema_version: Literal["benchmark-comparison.v1"] = "benchmark-comparison.v1"
    baseline_report_id: str
    candidate_report_id: str
    regressions: tuple[BenchmarkRegression, ...]
    has_regressions: bool
    semantic_fingerprint: str


def _percentile(values: list[float], quantile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    index = (len(ordered) - 1) * quantile
    lower = math.floor(index)
    upper = math.ceil(index)
    if lower == upper:
        return ordered[lower]
    fraction = index - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def summarize_distribution(values: list[float]) -> DistributionSummary:
    if not values:
        return DistributionSummary(
            count=0,
            minimum_ms=0,
            median_ms=0,
            mean_ms=0,
            p95_ms=0,
            maximum_ms=0,
            stdev_ms=0,
        )
    return DistributionSummary(
        count=len(values),
        minimum_ms=min(values),
        median_ms=statistics.median(values),
        mean_ms=statistics.fmean(values),
        p95_ms=_percentile(values, 0.95),
        maximum_ms=max(values),
        stdev_ms=statistics.pstdev(values) if len(values) > 1 else 0.0,
    )


def _stage_totals(trace: TraceBundle) -> dict[str, float]:
    totals: dict[str, float] = {}
    for stage in trace.stages:
        totals[stage.stage] = totals.get(stage.stage, 0.0) + stage.duration_ms
    return totals


def benchmark_case(
    case: BenchmarkCase,
    *,
    warmups: int = 1,
    iterations: int = 5,
) -> BenchmarkCaseResult:
    if warmups < 0 or iterations < 1:
        raise ValueError("warmups must be nonnegative and iterations must be positive")
    for _ in range(warmups):
        run_audit(
            case.program,
            case.evidence,
            case.policies,
            policy_stack=case.policy_stack,
            exceptions=case.exceptions,
            context=case.context,
            backend=case.backend,
            objective=case.objective,
            limits=case.limits,
        )

    samples: list[BenchmarkSample] = []
    last_trace: TraceBundle | None = None
    stage_samples: dict[str, list[float]] = {}
    for iteration in range(1, iterations + 1):
        recorder = TraceRecorder(
            "benchmark.audit",
            attributes={"case_id": case.case_id, "iteration": iteration},
        )
        result = run_audit(
            case.program,
            case.evidence,
            case.policies,
            policy_stack=case.policy_stack,
            exceptions=case.exceptions,
            context=case.context,
            backend=case.backend,
            objective=case.objective,
            limits=case.limits,
            trace=recorder,
        )
        trace = result.trace_bundle
        if trace is None:  # defensive: traced audits are part of the public contract
            raise RuntimeError("Audit did not return a trace bundle.")
        last_trace = trace
        stages = _stage_totals(trace)
        for stage, duration in stages.items():
            stage_samples.setdefault(stage, []).append(duration)
        selected = result.allocation_run.backend_selected.value if result.allocation_run else None
        samples.append(
            BenchmarkSample(
                iteration=iteration,
                duration_ms=trace.duration_ms,
                stage_duration_ms=stages,
                audit_status=result.status.value,
                backend_selected=selected,
                trace_id=trace.trace_id,
                semantic_fingerprint=result.semantic_fingerprint,
            )
        )
    assert last_trace is not None
    total = summarize_distribution([item.duration_ms for item in samples])
    stages = {name: summarize_distribution(values) for name, values in sorted(stage_samples.items())}
    payload = {
        "case": case.case_id,
        "backend": case.backend,
        "total": total,
        "stages": stages,
        "samples": samples,
    }
    return BenchmarkCaseResult(
        case_id=case.case_id,
        title=case.title,
        backend=case.backend,
        warmup_iterations=warmups,
        measured_iterations=iterations,
        total=total,
        stages=stages,
        samples=tuple(samples),
        last_trace=last_trace,
        tags=case.tags,
        semantic_fingerprint=semantic_fingerprint(payload),
    )


def run_benchmark_suite(
    suite_name: str,
    cases: tuple[BenchmarkCase, ...],
    *,
    warmups: int = 1,
    iterations: int = 5,
    metadata: dict[str, Any] | None = None,
) -> BenchmarkReport:
    results = tuple(benchmark_case(case, warmups=warmups, iterations=iterations) for case in cases)
    environment = BenchmarkEnvironment(
        python=platform.python_version(),
        implementation=platform.python_implementation(),
        platform=platform.platform(),
        machine=platform.machine(),
        processor=platform.processor(),
        reqgraph_version=__version__,
    )
    created_at = datetime.now(timezone.utc)
    payload = {
        "suite_name": suite_name,
        "environment": environment,
        "cases": results,
        "metadata": metadata or {},
    }
    fingerprint = semantic_fingerprint(payload)
    return BenchmarkReport(
        report_id=f"benchmark:{fingerprint.split(':', 1)[-1][:20]}",
        created_at=created_at,
        suite_name=suite_name,
        environment=environment,
        cases=results,
        metadata=metadata or {},
        semantic_fingerprint=fingerprint,
    )


def compare_benchmark_reports(
    baseline: BenchmarkReport,
    candidate: BenchmarkReport,
    *,
    threshold_percent: float = 20.0,
) -> BenchmarkComparison:
    if threshold_percent < 0:
        raise ValueError("threshold_percent must be nonnegative")
    baseline_cases = {case.case_id: case for case in baseline.cases}
    candidate_cases = {case.case_id: case for case in candidate.cases}
    observations: list[BenchmarkRegression] = []
    all_case_ids = sorted(set(baseline_cases) | set(candidate_cases))
    for case_id in all_case_ids:
        left = baseline_cases.get(case_id)
        right = candidate_cases.get(case_id)
        stage_names = {"total"}
        if left:
            stage_names.update(left.stages)
        if right:
            stage_names.update(right.stages)
        for stage in sorted(stage_names):
            left_value = (
                left.total.median_ms if stage == "total" and left else
                left.stages[stage].median_ms if left and stage in left.stages else None
            )
            right_value = (
                right.total.median_ms if stage == "total" and right else
                right.stages[stage].median_ms if right and stage in right.stages else None
            )
            if left_value is None or right_value is None:
                status = RegressionStatus.MISSING
                change = None
            elif left_value == 0:
                change = 0.0 if right_value == 0 else 100.0
                status = RegressionStatus.STABLE if right_value == 0 else RegressionStatus.REGRESSED
            else:
                change = ((right_value - left_value) / left_value) * 100.0
                if change > threshold_percent:
                    status = RegressionStatus.REGRESSED
                elif change < -threshold_percent:
                    status = RegressionStatus.IMPROVED
                else:
                    status = RegressionStatus.STABLE
            observations.append(
                BenchmarkRegression(
                    case_id=case_id,
                    stage=stage,
                    baseline_ms=left_value,
                    candidate_ms=right_value,
                    change_percent=change,
                    status=status,
                    threshold_percent=threshold_percent,
                )
            )
    payload = {
        "baseline": baseline.report_id,
        "candidate": candidate.report_id,
        "observations": observations,
    }
    return BenchmarkComparison(
        baseline_report_id=baseline.report_id,
        candidate_report_id=candidate.report_id,
        regressions=tuple(observations),
        has_regressions=any(item.status == RegressionStatus.REGRESSED for item in observations),
        semantic_fingerprint=semantic_fingerprint(payload),
    )
