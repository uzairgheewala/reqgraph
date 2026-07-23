from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field

from reqgraph.allocation import AllocationRun, Assignment, ObjectiveProfile
from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, FrozenModel
from reqgraph.contributions import ContributionLedger
from reqgraph.explanations import ExplanationGraph
from reqgraph.outcomes import OutcomeStatus, RequirementOutcome
from reqgraph.temporal import TemporalContext


class CertificateStatus(StrEnum):
    CERTIFIED = "certified"
    UNCERTIFIED = "uncertified"
    INVALID = "invalid"


class AuditInputFingerprints(FrozenModel):
    program: str
    evidence: str
    policy: str
    exceptions: str
    temporal_context: str
    objective: str


class AuditCertificate(FrozenModel):
    schema_version: Literal["audit-certificate.v1"] = "audit-certificate.v1"
    certificate_id: str
    certificate_status: CertificateStatus
    audit_status: OutcomeStatus
    temporal_context: TemporalContext
    input_fingerprints: AuditInputFingerprints
    program_id: str
    program_version: str
    catalog_id: str | None = None
    solver_backend: str
    solver_status: str
    objective_profile: ObjectiveProfile
    assignments: tuple[Assignment, ...]
    root_outcome: RequirementOutcome
    contribution_ledger_fingerprint: str
    explanation_graph_fingerprint: str
    validation_passed: bool
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str


class CertificateDivergence(FrozenModel):
    code: str
    message: str
    left: object | None = None
    right: object | None = None


class CertificateComparison(FrozenModel):
    schema_version: Literal["certificate-comparison.v1"] = "certificate-comparison.v1"
    equivalent: bool
    divergences: tuple[CertificateDivergence, ...]
    left_certificate_id: str
    right_certificate_id: str
    semantic_fingerprint: str


def build_audit_certificate(
    run: AllocationRun,
    *,
    context: TemporalContext,
    program_fingerprint: str,
    evidence_fingerprint: str,
    policy_fingerprint: str,
    exception_fingerprint: str,
    objective: ObjectiveProfile,
    contribution_ledger: ContributionLedger,
    explanation_graph: ExplanationGraph,
    diagnostics: tuple[Diagnostic, ...] = (),
) -> AuditCertificate:
    primary = run.solution_set.primary
    if primary is None:
        raise ValueError("Cannot build an audit certificate without a primary solution")
    validation_passed = run.validation is not None and run.validation.valid
    certificate_status = (
        CertificateStatus.CERTIFIED
        if validation_passed and primary.is_optimal
        else CertificateStatus.UNCERTIFIED
    )
    inputs = AuditInputFingerprints(
        program=program_fingerprint,
        evidence=evidence_fingerprint,
        policy=policy_fingerprint,
        exceptions=exception_fingerprint,
        temporal_context=semantic_fingerprint(context),
        objective=semantic_fingerprint(objective),
    )
    payload = {
        "certificate_status": certificate_status,
        "audit_status": primary.root_outcome.status,
        "context": context,
        "inputs": inputs,
        "program": {
            "id": run.problem.program.program_id,
            "version": run.problem.program.version,
            "catalog_id": run.problem.program.catalog_id,
        },
        "solver": {
            "backend": run.backend_selected,
            "status": run.solution_set.solve_status,
        },
        "objective": objective,
        "assignments": primary.assignments,
        "outcome": primary.root_outcome,
        "ledger": contribution_ledger.semantic_fingerprint,
        "explanation": explanation_graph.semantic_fingerprint,
        "validation": validation_passed,
        "diagnostics": diagnostics,
    }
    fingerprint = semantic_fingerprint(payload)
    return AuditCertificate(
        certificate_id=f"audit:{fingerprint.split(':', 1)[1][:24]}",
        certificate_status=certificate_status,
        audit_status=primary.root_outcome.status,
        temporal_context=context,
        input_fingerprints=inputs,
        program_id=run.problem.program.program_id,
        program_version=run.problem.program.version,
        catalog_id=run.problem.program.catalog_id,
        solver_backend=run.backend_selected.value,
        solver_status=run.solution_set.solve_status.value,
        objective_profile=objective,
        assignments=primary.assignments,
        root_outcome=primary.root_outcome,
        contribution_ledger_fingerprint=contribution_ledger.semantic_fingerprint,
        explanation_graph_fingerprint=explanation_graph.semantic_fingerprint,
        validation_passed=validation_passed,
        diagnostics=diagnostics,
        semantic_fingerprint=fingerprint,
    )


def compare_certificates(
    left: AuditCertificate,
    right: AuditCertificate,
) -> CertificateComparison:
    divergences: list[CertificateDivergence] = []
    checks = (
        ("AUDIT_STATUS", "Audit status changed.", left.audit_status, right.audit_status),
        ("PROGRAM_VERSION", "Governing program version changed.", left.program_version, right.program_version),
        ("ASSIGNMENTS", "Primary assignments changed.", left.assignments, right.assignments),
        ("OUTCOME", "Requirement outcome changed.", left.root_outcome, right.root_outcome),
        ("POLICY", "Effective policy fingerprint changed.", left.input_fingerprints.policy, right.input_fingerprints.policy),
        ("EXCEPTIONS", "Exception-set fingerprint changed.", left.input_fingerprints.exceptions, right.input_fingerprints.exceptions),
        ("EVIDENCE", "Evidence snapshot fingerprint changed.", left.input_fingerprints.evidence, right.input_fingerprints.evidence),
        ("SOLVER", "Solver backend changed.", left.solver_backend, right.solver_backend),
    )
    for code, message, left_value, right_value in checks:
        if left_value != right_value:
            divergences.append(
                CertificateDivergence(
                    code=code,
                    message=message,
                    left=left_value,
                    right=right_value,
                )
            )
    payload = {
        "left": left.certificate_id,
        "right": right.certificate_id,
        "divergences": divergences,
    }
    return CertificateComparison(
        equivalent=not divergences,
        divergences=tuple(divergences),
        left_certificate_id=left.certificate_id,
        right_certificate_id=right.certificate_id,
        semantic_fingerprint=semantic_fingerprint(payload),
    )
