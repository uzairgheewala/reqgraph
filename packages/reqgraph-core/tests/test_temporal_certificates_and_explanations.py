from __future__ import annotations

from datetime import date

from reqgraph.audit import replay_audit, run_audit, run_versioned_audit
from reqgraph.certificates import compare_certificates
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.explanations import ExplanationAudience, project_explanation
from reqgraph.outcomes import OutcomeStatus
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.temporal import TemporalContext


def program(version: str, course_id: str, start: str, end: str):
    return RequirementProgramVersion.model_validate(
        {
            "program_id": "demo:versioned",
            "version": version,
            "title": f"Version {version}",
            "catalog_id": f"catalog:{version}",
            "effective_interval": {"valid_from": start, "valid_until": end},
            "courses": [{"course_id": course_id, "version": version, "units": 4}],
            "root": {
                "kind": "exact_course",
                "node_id": "core",
                "course_id": course_id,
            },
        }
    )


def evidence(course_id: str):
    return EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:versioned",
            "version": "1",
            "student_id": "student:1",
            "items": [
                {
                    "evidence_id": "attempt:core",
                    "course_id": course_id,
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                }
            ],
        }
    )


def test_versioned_selection_uses_effective_program_and_historical_replay_is_stable():
    old = program("2025", "DEMO:OLD:100", "2025-01-01", "2025-12-31")
    current = program("2026", "DEMO:NEW:100", "2026-01-01", "2026-12-31")
    selection, result = run_versioned_audit(
        (old, current),
        evidence("DEMO:OLD:100"),
        context=TemporalContext(as_of=date(2025, 7, 1)),
        backend="exhaustive",
    )
    assert selection.selected_version == "2025"
    assert result.status == OutcomeStatus.SATISFIED
    expected = result.certificate

    replay = replay_audit(
        expected,
        old,
        evidence("DEMO:OLD:100"),
        backend="exhaustive",
    )
    assert replay.reproduced
    assert replay.comparison.equivalent

    changed = run_audit(
        current,
        evidence("DEMO:OLD:100"),
        context=TemporalContext(as_of=date(2026, 7, 1)),
        backend="exhaustive",
    )
    comparison = compare_certificates(expected, changed.certificate)
    assert not comparison.equivalent
    codes = {item.code for item in comparison.divergences}
    assert "PROGRAM_VERSION" in codes
    assert "AUDIT_STATUS" in codes


def test_certificate_is_deterministic_and_explanation_graph_is_auditable():
    p = program("2026", "DEMO:NEW:100", "2026-01-01", "2026-12-31")
    e = evidence("DEMO:NEW:100")
    context = TemporalContext(as_of=date(2026, 7, 1))
    left = run_audit(p, e, context=context, backend="exhaustive")
    right = run_audit(p, e, context=context, backend="exhaustive")
    assert left.certificate.certificate_id == right.certificate.certificate_id
    assert left.certificate.semantic_fingerprint == right.certificate.semantic_fingerprint
    assert left.explanation_graph.semantic_fingerprint == right.explanation_graph.semantic_fingerprint
    assert left.certificate.validation_passed
    assert left.explanation_graph.root_fact_ids
    assert any(fact.code == "ROOT_OUTCOME" for fact in left.explanation_graph.facts)
    assert any(fact.code == "ASSIGNMENT_SELECTED" for fact in left.explanation_graph.facts)

    student = project_explanation(left.explanation_graph, ExplanationAudience.STUDENT)
    developer = project_explanation(left.explanation_graph, ExplanationAudience.DEVELOPER)
    assert student.summary
    assert developer.summary
    assert len(developer.sections) >= len(student.sections)


def test_pending_consequential_information_emits_uncertainty_explanation():
    p = program("2026", "DEMO:NEW:100", "2026-01-01", "2026-12-31")
    uncertain = EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:uncertain",
            "version": "1",
            "student_id": "student:1",
            "items": [
                {
                    "evidence_id": "attempt:core",
                    "course_id": "DEMO:NEW:100",
                    "status": "completed",
                    "grade": None,
                    "units_earned": 4,
                }
            ],
        }
    )
    constrained = p.model_copy(
        update={
            "root": p.root.model_copy(
                update={"constraints": p.root.constraints.model_copy(update={"minimum_grade": "C"})}
            )
        }
    )
    result = run_audit(
        constrained,
        uncertain,
        context=TemporalContext(as_of=date(2026, 7, 1)),
        backend="exhaustive",
    )
    assert result.status == OutcomeStatus.INDETERMINATE
    assert result.certificate is not None
    assert any(fact.category.value == "uncertainty" for fact in result.explanation_graph.facts)


def test_catalog_override_exception_selects_nondefault_effective_version():
    old = program("2025", "DEMO:OLD:100", "2025-01-01", "2026-12-31")
    current = program("2026", "DEMO:NEW:100", "2026-01-01", "2026-12-31")
    from reqgraph.exceptions import ExceptionSetVersion

    exceptions = ExceptionSetVersion.model_validate(
        {
            "exception_set_id": "exceptions:catalog",
            "version": "1",
            "exceptions": [
                {
                    "kind": "catalog_override",
                    "exception_id": "exception:catalog-2025",
                    "catalog_id": "catalog:2025",
                    "program_version": "2025",
                }
            ],
        }
    )
    selection, result = run_versioned_audit(
        (old, current),
        evidence("DEMO:OLD:100"),
        context=TemporalContext(as_of=date(2026, 7, 1)),
        exceptions=exceptions,
        backend="exhaustive",
    )
    assert selection.selected_version == "2025"
    assert result is not None and result.status == OutcomeStatus.SATISFIED
    assert result.context.requested_catalog_id == "catalog:2025"


def test_direct_audit_rejects_program_outside_effective_interval():
    expired = program("2025", "DEMO:OLD:100", "2025-01-01", "2025-12-31")
    result = run_audit(
        expired,
        evidence("DEMO:OLD:100"),
        context=TemporalContext(as_of=date(2026, 7, 1)),
        backend="exhaustive",
    )
    assert result.status == OutcomeStatus.INVALID_PROGRAM
    assert result.certificate is None
    assert any(item.code == "VER-E003" for item in result.diagnostics)
