from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import Field

from reqgraph.common import FrozenModel, ProvenanceRef, SemanticId, VersionId
from reqgraph.grades import GradePolicy


class AttemptStatus(StrEnum):
    COMPLETED = "completed"
    IN_PROGRESS = "in_progress"
    FAILED = "failed"
    WITHDRAWN = "withdrawn"
    PENDING = "pending"


class CourseAttempt(FrozenModel):
    kind: Literal["course_attempt"] = "course_attempt"
    evidence_id: SemanticId
    course_id: SemanticId
    course_version: VersionId | None = None
    status: AttemptStatus
    grade: str | None = None
    units_earned: float | None = Field(default=None, ge=0)
    term: str | None = None
    completed_on: date | None = None
    source_system: str = "manual"
    residency: str | None = None
    provenance: tuple[ProvenanceRef, ...] = ()


EvidenceItem = CourseAttempt


class EvidenceSnapshot(FrozenModel):
    schema_version: Literal["evidence-snapshot.v1"] = "evidence-snapshot.v1"
    snapshot_id: SemanticId
    version: VersionId
    student_id: SemanticId
    items: tuple[EvidenceItem, ...]


class RepeatRule(StrEnum):
    HIGHEST_GRADE = "highest_grade"
    LATEST = "latest"
    ALL_ATTEMPTS = "all_attempts"


class EvidencePolicySet(FrozenModel):
    schema_version: Literal["evidence-policy-set.v1"] = "evidence-policy-set.v1"
    policy_id: SemanticId = "default-evidence-policy"
    version: VersionId = "1"
    repeat_rule: RepeatRule = RepeatRule.HIGHEST_GRADE
    allow_in_progress_provisional: bool = True
    grade_policy: GradePolicy = GradePolicy()


class CanonicalEvidence(FrozenModel):
    canonical_id: SemanticId
    course_id: SemanticId
    selected_attempt_ids: tuple[SemanticId, ...]
    shadowed_attempt_ids: tuple[SemanticId, ...] = ()
    status: AttemptStatus
    grade: str | None = None
    units_earned: float | None = None
    residency: str | None = None
    source_systems: frozenset[str] = frozenset()


class EvidenceNormalizationResult(FrozenModel):
    canonical_items: tuple[CanonicalEvidence, ...]
    diagnostics: tuple["Diagnostic", ...] = ()


from reqgraph.common import Diagnostic  # noqa: E402
