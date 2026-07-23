from __future__ import annotations

from collections import defaultdict

from reqgraph.common import Diagnostic, Severity
from reqgraph.evidence import (
    AttemptStatus,
    CanonicalEvidence,
    CourseAttempt,
    EvidenceNormalizationResult,
    EvidencePolicySet,
    EvidenceSnapshot,
    RepeatRule,
)


def _latest_key(attempt: CourseAttempt) -> tuple[str, str]:
    return (attempt.completed_on.isoformat() if attempt.completed_on else "", attempt.term or "")


def normalize_evidence(
    snapshot: EvidenceSnapshot,
    policies: EvidencePolicySet | None = None,
) -> EvidenceNormalizationResult:
    policies = policies or EvidencePolicySet()
    grouped: dict[str, list[CourseAttempt]] = defaultdict(list)
    for item in snapshot.items:
        grouped[item.course_id].append(item)

    canonical: list[CanonicalEvidence] = []
    diagnostics: list[Diagnostic] = []

    for course_id, attempts in sorted(grouped.items()):
        ordered = sorted(attempts, key=lambda a: (a.evidence_id, _latest_key(a)))
        selected: list[CourseAttempt]

        if policies.repeat_rule == RepeatRule.ALL_ATTEMPTS:
            selected = ordered
        elif policies.repeat_rule == RepeatRule.LATEST:
            selected = [max(ordered, key=_latest_key)]
        else:
            scored = [(policies.grade_policy.score(a.grade), _latest_key(a), a) for a in ordered]
            known = [row for row in scored if row[0] is not None]
            if known:
                selected = [max(known, key=lambda row: (row[0], row[1]))[2]]
            else:
                selected = [max(ordered, key=_latest_key)]
                diagnostics.append(
                    Diagnostic(
                        code="EVD-W001",
                        severity=Severity.WARNING,
                        message=f"No comparable grade was available for repeated course {course_id}; latest attempt selected.",
                        entity_refs=tuple(a.evidence_id for a in ordered),
                    )
                )

        for index, attempt in enumerate(selected):
            suffix = f":{index + 1}" if len(selected) > 1 else ""
            shadowed = tuple(a.evidence_id for a in ordered if a not in selected)
            canonical.append(
                CanonicalEvidence(
                    canonical_id=f"canonical:{course_id}{suffix}",
                    course_id=course_id,
                    course_version=attempt.course_version,
                    selected_attempt_ids=(attempt.evidence_id,),
                    shadowed_attempt_ids=shadowed,
                    status=attempt.status,
                    grade=attempt.grade,
                    units_earned=attempt.units_earned,
                    residency=attempt.residency,
                    origin=attempt.origin,
                    source_systems=frozenset({attempt.source_system}),
                    provenance=attempt.provenance,
                )
            )

    return EvidenceNormalizationResult(
        canonical_items=tuple(canonical),
        diagnostics=tuple(diagnostics),
    )
