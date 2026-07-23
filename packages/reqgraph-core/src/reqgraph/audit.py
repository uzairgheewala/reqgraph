from __future__ import annotations

from typing import Literal

from reqgraph.allocation import ObjectiveProfile, SolveLimits, SolverBackendName, build_allocation_problem
from reqgraph.canonical import semantic_fingerprint
from reqgraph.certificates import (
    AuditCertificate,
    CertificateComparison,
    build_audit_certificate,
    compare_certificates,
)
from reqgraph.common import Diagnostic, FrozenModel, Severity
from reqgraph.compiler import CompilationArtifact, compile_program
from reqgraph.contributions import ContributionLedger, build_contribution_ledger
from reqgraph.eligibility import EligibilityGraph, build_eligibility_graph
from reqgraph.evidence import EvidencePolicySet, EvidenceSnapshot
from reqgraph.exceptions import ExceptionOverlayArtifact, ExceptionSetVersion, apply_exception_set
from reqgraph.explanations import (
    ExplanationAudience,
    ExplanationGraph,
    ExplanationProjection,
    build_explanation_graph,
    project_explanation,
)
from reqgraph.outcomes import OutcomeStatus
from reqgraph.policies import AcademicPolicySet, PolicyResolution, PolicyStack, resolve_policy_stack
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.solvers.service import solve_allocation
from reqgraph.telemetry import (
    CancellationToken,
    ExecutionCancelled,
    PipelineStage,
    SpanStatus,
    TraceBundle,
    TraceRecorder,
)
from reqgraph.temporal import (
    TemporalContext,
    VersionedSelection,
    effective_interval_diagnostic,
    select_effective_version,
)


class AuditResult(FrozenModel):
    schema_version: Literal["audit-result.v1"] = "audit-result.v1"
    status: OutcomeStatus
    context: TemporalContext
    base_compilation: CompilationArtifact
    effective_compilation: CompilationArtifact | None = None
    policy_resolution: PolicyResolution | None = None
    exception_overlay: ExceptionOverlayArtifact | None = None
    eligibility_graph: EligibilityGraph | None = None
    allocation_run: "AllocationRun | None" = None
    contribution_ledger: ContributionLedger | None = None
    explanation_graph: ExplanationGraph | None = None
    projections: tuple[ExplanationProjection, ...] = ()
    certificate: AuditCertificate | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str | None = None
    trace_bundle: TraceBundle | None = None


class AuditReplayResult(FrozenModel):
    schema_version: Literal["audit-replay-result.v1"] = "audit-replay-result.v1"
    replay: AuditResult
    comparison: CertificateComparison | None = None
    reproduced: bool = False
    diagnostics: tuple[Diagnostic, ...] = ()


from reqgraph.allocation import AllocationRun  # noqa: E402

AuditResult.model_rebuild()


def run_audit(
    program: RequirementProgramVersion | dict,
    snapshot: EvidenceSnapshot,
    policies: AcademicPolicySet | None = None,
    *,
    policy_stack: PolicyStack | None = None,
    exceptions: ExceptionSetVersion | None = None,
    context: TemporalContext | None = None,
    backend: SolverBackendName | str = SolverBackendName.AUTO,
    objective: ObjectiveProfile | None = None,
    limits: SolveLimits | None = None,
    audiences: tuple[ExplanationAudience, ...] = (
        ExplanationAudience.STUDENT,
        ExplanationAudience.ADVISOR,
        ExplanationAudience.DEVELOPER,
    ),
    trace: TraceRecorder | None = None,
    cancellation: CancellationToken | None = None,
) -> AuditResult:
    context = context or TemporalContext()
    objective = objective or ObjectiveProfile()
    trace = trace or TraceRecorder(
        "audit",
        attributes={"backend_requested": str(backend), "program_type": type(program).__name__},
    )
    cancellation = cancellation or CancellationToken()

    def checkpoint() -> None:
        cancellation.raise_if_cancelled()

    def complete(result: AuditResult, status: SpanStatus | None = None) -> AuditResult:
        for diagnostic in result.diagnostics:
            trace.diagnostic(diagnostic)
        bundle = trace.finish(status, audit_status=result.status.value)
        return result.model_copy(update={"trace_bundle": bundle})

    try:
        checkpoint()
        with trace.span(PipelineStage.COMPILE_BASE.value):
            base_compilation = compile_program(program)
        if base_compilation.normalized_program is None:
            return complete(
                AuditResult(
                    status=OutcomeStatus.INVALID_PROGRAM,
                    context=context,
                    base_compilation=base_compilation,
                    diagnostics=base_compilation.diagnostics,
                )
            )
        applicability = effective_interval_diagnostic(
            base_compilation.normalized_program.effective_interval,
            context,
            code="VER-E003",
            entity_type="Requirement program version",
            entity_id=(
                f"{base_compilation.normalized_program.program_id}:"
                f"{base_compilation.normalized_program.version}"
            ),
        )
        if applicability is not None:
            return complete(
                AuditResult(
                    status=OutcomeStatus.INVALID_PROGRAM,
                    context=context,
                    base_compilation=base_compilation,
                    diagnostics=(*base_compilation.diagnostics, applicability),
                )
            )

        checkpoint()
        with trace.span(PipelineStage.RESOLVE_POLICY.value):
            policy_resolution = resolve_policy_stack(
                policy_stack,
                context,
                policies or EvidencePolicySet(),
            )
        checkpoint()
        with trace.span(PipelineStage.APPLY_EXCEPTIONS.value):
            overlay = apply_exception_set(
                base_compilation.normalized_program,
                snapshot,
                exceptions,
                context,
            )
        checkpoint()
        with trace.span(PipelineStage.COMPILE_EFFECTIVE.value):
            effective_compilation = compile_program(overlay.effective_program)
        diagnostics = [
            *base_compilation.diagnostics,
            *policy_resolution.diagnostics,
            *overlay.diagnostics,
            *effective_compilation.diagnostics,
        ]
        if effective_compilation.normalized_program is None:
            return complete(
                AuditResult(
                    status=OutcomeStatus.INVALID_PROGRAM,
                    context=context,
                    base_compilation=base_compilation,
                    effective_compilation=effective_compilation,
                    policy_resolution=policy_resolution,
                    exception_overlay=overlay,
                    diagnostics=tuple(diagnostics),
                )
            )

        checkpoint()
        with trace.span(PipelineStage.BUILD_ELIGIBILITY.value):
            graph = build_eligibility_graph(
                effective_compilation.normalized_program,
                overlay.effective_evidence,
                policy_resolution.effective_policy,
                overlay,
                context,
            )
        checkpoint()
        with trace.span(PipelineStage.BUILD_ALLOCATION.value):
            problem = build_allocation_problem(
                effective_compilation.normalized_program,
                graph,
                overlay,
            )
        checkpoint()
        with trace.span(
            PipelineStage.SOLVE.value,
            topology=problem.topology.value,
            estimated_state_count=problem.estimated_state_count,
        ):
            allocation_run = solve_allocation(problem, backend, objective, limits)
        diagnostics.extend(graph.diagnostics)
        diagnostics.extend(allocation_run.diagnostics)

        primary = allocation_run.solution_set.primary
        valid_primary = (
            primary is not None
            and allocation_run.validation is not None
            and allocation_run.validation.valid
        )
        if not valid_primary:
            status = OutcomeStatus.INDETERMINATE
            payload = {
                "base": base_compilation.semantic_fingerprint,
                "effective": effective_compilation.semantic_fingerprint,
                "policy": policy_resolution.semantic_fingerprint,
                "exceptions": overlay.semantic_fingerprint,
                "graph": graph,
                "run": allocation_run.semantic_fingerprint,
                "diagnostics": diagnostics,
            }
            return complete(
                AuditResult(
                    status=status,
                    context=context,
                    base_compilation=base_compilation,
                    effective_compilation=effective_compilation,
                    policy_resolution=policy_resolution,
                    exception_overlay=overlay,
                    eligibility_graph=graph,
                    allocation_run=allocation_run,
                    diagnostics=tuple(diagnostics),
                    semantic_fingerprint=semantic_fingerprint(payload),
                )
            )

        checkpoint()
        with trace.span(PipelineStage.BUILD_CONTRIBUTIONS.value):
            ledger = build_contribution_ledger(problem, primary)
        checkpoint()
        with trace.span(PipelineStage.BUILD_EXPLANATION.value):
            explanation = build_explanation_graph(
                graph,
                allocation_run,
                ledger,
                policy_resolution=policy_resolution,
                exception_overlay=overlay,
            )
            projections = tuple(project_explanation(explanation, audience) for audience in audiences)
        checkpoint()
        with trace.span(PipelineStage.BUILD_CERTIFICATE.value):
            certificate = build_audit_certificate(
                allocation_run,
                context=context,
                program_fingerprint=effective_compilation.semantic_fingerprint or "",
                evidence_fingerprint=semantic_fingerprint(overlay.effective_evidence),
                policy_fingerprint=policy_resolution.semantic_fingerprint,
                exception_fingerprint=overlay.semantic_fingerprint,
                objective=objective,
                contribution_ledger=ledger,
                explanation_graph=explanation,
                diagnostics=tuple(diagnostics),
            )
        payload = {
            "context": context,
            "base": base_compilation.semantic_fingerprint,
            "effective": effective_compilation.semantic_fingerprint,
            "policy": policy_resolution.semantic_fingerprint,
            "exceptions": overlay.semantic_fingerprint,
            "graph": graph,
            "run": allocation_run.semantic_fingerprint,
            "ledger": ledger.semantic_fingerprint,
            "explanation": explanation.semantic_fingerprint,
            "certificate": certificate.semantic_fingerprint,
        }
        return complete(
            AuditResult(
                status=primary.root_outcome.status,
                context=context,
                base_compilation=base_compilation,
                effective_compilation=effective_compilation,
                policy_resolution=policy_resolution,
                exception_overlay=overlay,
                eligibility_graph=graph,
                allocation_run=allocation_run,
                contribution_ledger=ledger,
                explanation_graph=explanation,
                projections=projections,
                certificate=certificate,
                diagnostics=tuple(diagnostics),
                semantic_fingerprint=semantic_fingerprint(payload),
            )
        )
    except ExecutionCancelled:
        trace.finish(SpanStatus.CANCELLED)
        raise
    except Exception:
        trace.finish(SpanStatus.ERROR)
        raise


def run_versioned_audit(
    programs: tuple[RequirementProgramVersion, ...],
    snapshot: EvidenceSnapshot,
    *,
    context: TemporalContext | None = None,
    requested_program_id: str | None = None,
    requested_version: str | None = None,
    **kwargs,
) -> tuple[VersionedSelection[RequirementProgramVersion], AuditResult | None]:
    context = context or TemporalContext()
    candidate_programs = tuple(programs)
    effective_requested_version = requested_version or context.requested_program_version
    effective_catalog_id = context.requested_catalog_id
    exception_set = kwargs.get("exceptions")
    if exception_set is not None and exception_set.effective_interval.contains(context.as_of):
        active_overrides = sorted(
            (
                item
                for item in exception_set.exceptions
                if item.kind == "catalog_override"
                and item.effective_interval.contains(context.as_of)
            ),
            key=lambda item: (item.priority, item.exception_id, item.version),
        )
        if active_overrides:
            override = active_overrides[-1]
            effective_requested_version = override.program_version or effective_requested_version
            effective_catalog_id = override.catalog_id or effective_catalog_id
    if effective_catalog_id is not None:
        candidate_programs = tuple(
            item for item in candidate_programs if item.catalog_id == effective_catalog_id
        )
    effective_context = context.model_copy(
        update={
            "requested_catalog_id": effective_catalog_id,
            "requested_program_version": effective_requested_version,
        }
    )
    selection = select_effective_version(
        candidate_programs,
        effective_context,
        id_attribute="program_id",
        requested_id=requested_program_id,
        requested_version=effective_requested_version,
    )
    if selection.selected is None:
        return selection, None
    return selection, run_audit(selection.selected, snapshot, context=effective_context, **kwargs)


def replay_audit(
    expected: AuditCertificate,
    program: RequirementProgramVersion | dict,
    snapshot: EvidenceSnapshot,
    policies: AcademicPolicySet | None = None,
    **kwargs,
) -> AuditReplayResult:
    replay = run_audit(
        program,
        snapshot,
        policies,
        context=expected.temporal_context,
        **kwargs,
    )
    diagnostics = list(replay.diagnostics)
    if replay.certificate is None:
        diagnostics.append(
            Diagnostic(
                code="VER-E002",
                severity=Severity.ERROR,
                message="Replay did not produce a certificate.",
            )
        )
        return AuditReplayResult(
            replay=replay,
            diagnostics=tuple(diagnostics),
        )
    comparison = compare_certificates(expected, replay.certificate)
    if not comparison.equivalent:
        diagnostics.append(
            Diagnostic(
                code="VER-W002",
                severity=Severity.WARNING,
                message="Replay produced a semantically different certificate.",
                details={
                    "divergence_codes": [item.code for item in comparison.divergences]
                },
            )
        )
    return AuditReplayResult(
        replay=replay,
        comparison=comparison,
        reproduced=comparison.equivalent,
        diagnostics=tuple(diagnostics),
    )
