from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field

from reqgraph.common import FrozenModel, ProvenanceRef, SemanticId, VersionId
from reqgraph.policies import AcademicPolicySet, RepeatRule


class AttemptStatus(StrEnum):
    COMPLETED = "completed"
    IN_PROGRESS = "in_progress"
    FAILED = "failed"
    WITHDRAWN = "withdrawn"
    PENDING = "pending"


class EvidenceOrigin(StrEnum):
    HOME = "home"
    TRANSFER = "transfer"
    TEST = "test"
    MANUAL = "manual"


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
    observed_at: datetime | None = None
    source_system: str = "manual"
    origin: EvidenceOrigin = EvidenceOrigin.HOME
    residency: str | None = None
    provenance: tuple[ProvenanceRef, ...] = ()


EvidenceItem = CourseAttempt


class EvidenceSnapshot(FrozenModel):
    schema_version: Literal["evidence-snapshot.v1"] = "evidence-snapshot.v1"
    snapshot_id: SemanticId
    version: VersionId
    student_id: SemanticId
    observed_at: datetime | None = None
    items: tuple[EvidenceItem, ...]


# Backward-compatible name retained for Milestone A/B integrations.
EvidencePolicySet = AcademicPolicySet


class CanonicalEvidence(FrozenModel):
    canonical_id: SemanticId
    course_id: SemanticId
    course_version: VersionId | None = None
    selected_attempt_ids: tuple[SemanticId, ...]
    shadowed_attempt_ids: tuple[SemanticId, ...] = ()
    status: AttemptStatus
    grade: str | None = None
    units_earned: float | None = None
    residency: str | None = None
    origin: EvidenceOrigin = EvidenceOrigin.HOME
    source_systems: frozenset[str] = frozenset()
    provenance: tuple[ProvenanceRef, ...] = ()


class EvidenceNormalizationResult(FrozenModel):
    canonical_items: tuple[CanonicalEvidence, ...]
    diagnostics: tuple["Diagnostic", ...] = ()


from reqgraph.common import Diagnostic  # noqa: E402


__all__ = [
    "AcademicPolicySet",
    "AttemptStatus",
    "CanonicalEvidence",
    "CourseAttempt",
    "EvidenceItem",
    "EvidenceNormalizationResult",
    "EvidenceOrigin",
    "EvidencePolicySet",
    "EvidenceSnapshot",
    "RepeatRule",
]
