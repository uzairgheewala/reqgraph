from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal, Union

from pydantic import Field, model_validator

from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, FrozenModel, ProvenanceRef, SemanticId, Severity, VersionId
from reqgraph.evidence import AttemptStatus, EvidenceOrigin, EvidenceSnapshot
from reqgraph.requirements import (
    AllOfNode,
    AnyOfNode,
    AtLeastNode,
    AtMostNode,
    CourseCountNode,
    CreditMinimumNode,
    DistinctCountNode,
    EvidenceConstraints,
    ExactlyNode,
    GpaMinimumNode,
    RequirementNode,
    RequirementProgramVersion,
)
from reqgraph.temporal import EffectiveInterval, TemporalContext


class ExceptionOperation(StrEnum):
    WAIVE = "waive"
    SUBSTITUTE = "substitute"
    EXCLUDE = "exclude"
    THRESHOLD_OVERRIDE = "threshold_override"
    RECLASSIFY_EVIDENCE = "reclassify_evidence"
    PERMIT_SHARING = "permit_sharing"
    FORCE_ASSIGNMENT = "force_assignment"
    SELECT_CATALOG = "select_catalog"


class ExceptionBase(FrozenModel):
    exception_id: SemanticId
    version: VersionId = "1"
    priority: int = 0
    effective_interval: EffectiveInterval = EffectiveInterval()
    approved_by: str | None = None
    reason: str | None = None
    provenance: tuple[ProvenanceRef, ...] = ()


class WaiverException(ExceptionBase):
    kind: Literal["waiver"] = "waiver"
    operation: Literal[ExceptionOperation.WAIVE] = ExceptionOperation.WAIVE
    target_requirement_id: SemanticId


class SubstitutionException(ExceptionBase):
    kind: Literal["substitution"] = "substitution"
    operation: Literal[ExceptionOperation.SUBSTITUTE] = ExceptionOperation.SUBSTITUTE
    target_requirement_id: SemanticId
    evidence_id: SemanticId | None = None
    course_id: SemanticId | None = None

    @model_validator(mode="after")
    def require_source(self) -> "SubstitutionException":
        if self.evidence_id is None and self.course_id is None:
            raise ValueError("substitution requires evidence_id or course_id")
        return self


class ExclusionException(ExceptionBase):
    kind: Literal["exclusion"] = "exclusion"
    operation: Literal[ExceptionOperation.EXCLUDE] = ExceptionOperation.EXCLUDE
    evidence_id: SemanticId | None = None
    course_id: SemanticId | None = None
    target_requirement_id: SemanticId | None = None

    @model_validator(mode="after")
    def require_source(self) -> "ExclusionException":
        if self.evidence_id is None and self.course_id is None:
            raise ValueError("exclusion requires evidence_id or course_id")
        return self


class ThresholdOverrideException(ExceptionBase):
    kind: Literal["threshold_override"] = "threshold_override"
    operation: Literal[ExceptionOperation.THRESHOLD_OVERRIDE] = ExceptionOperation.THRESHOLD_OVERRIDE
    target_requirement_id: SemanticId
    field: Literal["count", "credits", "minimum_grade", "minimum_gpa"]
    value: int | float | str


class EvidenceReclassificationException(ExceptionBase):
    kind: Literal["evidence_reclassification"] = "evidence_reclassification"
    operation: Literal[ExceptionOperation.RECLASSIFY_EVIDENCE] = ExceptionOperation.RECLASSIFY_EVIDENCE
    evidence_id: SemanticId
    course_id: SemanticId | None = None
    status: AttemptStatus | None = None
    grade: str | None = None
    units_earned: float | None = Field(default=None, ge=0)
    residency: str | None = None
    origin: EvidenceOrigin | None = None


class SharingPermissionException(ExceptionBase):
    kind: Literal["sharing_permission"] = "sharing_permission"
    operation: Literal[ExceptionOperation.PERMIT_SHARING] = ExceptionOperation.PERMIT_SHARING
    left_scope_id: SemanticId
    right_scope_id: SemanticId
    evidence_id: SemanticId | None = None
    course_id: SemanticId | None = None
    additional_shared_uses: int = Field(default=1, ge=1)


class ForcedAssignmentException(ExceptionBase):
    kind: Literal["forced_assignment"] = "forced_assignment"
    operation: Literal[ExceptionOperation.FORCE_ASSIGNMENT] = ExceptionOperation.FORCE_ASSIGNMENT
    evidence_id: SemanticId
    target_requirement_id: SemanticId


class CatalogOverrideException(ExceptionBase):
    kind: Literal["catalog_override"] = "catalog_override"
    operation: Literal[ExceptionOperation.SELECT_CATALOG] = ExceptionOperation.SELECT_CATALOG
    catalog_id: SemanticId | None = None
    program_version: VersionId | None = None


AcademicException = Annotated[
    Union[
        WaiverException,
        SubstitutionException,
        ExclusionException,
        ThresholdOverrideException,
        EvidenceReclassificationException,
        SharingPermissionException,
        ForcedAssignmentException,
        CatalogOverrideException,
    ],
    Field(discriminator="kind"),
]


class ExceptionSetVersion(FrozenModel):
    schema_version: Literal["exception-set.v1"] = "exception-set.v1"
    exception_set_id: SemanticId = "no-exceptions"
    version: VersionId = "1"
    student_id: SemanticId | None = None
    effective_interval: EffectiveInterval = EffectiveInterval()
    exceptions: tuple[AcademicException, ...] = ()


class AppliedExceptionFact(FrozenModel):
    exception_id: SemanticId
    operation: ExceptionOperation
    status: Literal["applied", "ignored", "invalid"]
    message: str
    entity_refs: tuple[str, ...] = ()


class ExceptionOverlayArtifact(FrozenModel):
    schema_version: Literal["exception-overlay.v1"] = "exception-overlay.v1"
    context: TemporalContext
    base_program: RequirementProgramVersion
    effective_program: RequirementProgramVersion
    base_evidence: EvidenceSnapshot
    effective_evidence: EvidenceSnapshot
    exception_set: ExceptionSetVersion
    waived_requirement_ids: tuple[SemanticId, ...] = ()
    substitutions: tuple[SubstitutionException, ...] = ()
    exclusions: tuple[ExclusionException, ...] = ()
    sharing_permissions: tuple[SharingPermissionException, ...] = ()
    forced_assignments: tuple[ForcedAssignmentException, ...] = ()
    catalog_overrides: tuple[CatalogOverrideException, ...] = ()
    facts: tuple[AppliedExceptionFact, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str


def _walk(node: RequirementNode):
    yield node
    for child in getattr(node, "children", ()):
        yield from _walk(child)
    selector = getattr(node, "selector", None)
    if selector is not None:
        yield selector


def _update_node(node: RequirementNode, overrides: dict[str, ThresholdOverrideException]) -> RequirementNode:
    children = getattr(node, "children", None)
    if children is not None:
        node = node.model_copy(
            update={"children": tuple(_update_node(child, overrides) for child in children)}
        )
    selector = getattr(node, "selector", None)
    if selector is not None:
        node = node.model_copy(update={"selector": _update_node(selector, overrides)})

    override = overrides.get(node.node_id)
    if override is None:
        return node
    if override.field == "count" and isinstance(
        node, (CourseCountNode, DistinctCountNode, AtLeastNode, AtMostNode, ExactlyNode)
    ):
        return node.model_copy(update={"count": int(override.value)})
    if override.field == "credits" and isinstance(node, CreditMinimumNode):
        return node.model_copy(update={"credits": float(override.value)})
    if override.field == "minimum_gpa" and isinstance(node, GpaMinimumNode):
        return node.model_copy(update={"minimum_gpa": float(override.value)})
    if override.field == "minimum_grade" and hasattr(node, "constraints"):
        constraints: EvidenceConstraints = getattr(node, "constraints")
        return node.model_copy(
            update={
                "constraints": constraints.model_copy(
                    update={"minimum_grade": str(override.value)}
                )
            }
        )
    return node


def apply_exception_set(
    program: RequirementProgramVersion,
    evidence: EvidenceSnapshot,
    exception_set: ExceptionSetVersion | None = None,
    context: TemporalContext | None = None,
) -> ExceptionOverlayArtifact:
    context = context or TemporalContext()
    exception_set = exception_set or ExceptionSetVersion()
    node_ids = {node.node_id for node in _walk(program.root)}
    evidence_ids = {item.evidence_id for item in evidence.items}

    facts: list[AppliedExceptionFact] = []
    diagnostics: list[Diagnostic] = []
    active: list[AcademicException] = []
    set_is_effective = exception_set.effective_interval.contains(context.as_of)
    for item in exception_set.exceptions:
        if set_is_effective and item.effective_interval.contains(context.as_of):
            active.append(item)
        else:
            facts.append(
                AppliedExceptionFact(
                    exception_id=item.exception_id,
                    operation=item.operation,
                    status="ignored",
                    message=(
                        "Exception set is not effective for the audit date."
                        if not set_is_effective
                        else "Exception is not effective for the audit date."
                    ),
                )
            )
    active.sort(key=lambda item: (item.priority, item.exception_id, item.version))

    threshold_overrides: dict[str, ThresholdOverrideException] = {}
    reclassifications: dict[str, EvidenceReclassificationException] = {}
    waivers: list[WaiverException] = []
    substitutions: list[SubstitutionException] = []
    exclusions: list[ExclusionException] = []
    sharing: list[SharingPermissionException] = []
    forced: list[ForcedAssignmentException] = []
    catalogs: list[CatalogOverrideException] = []
    conflict_sources: dict[tuple[str, str], list[str]] = {}

    for item in active:
        invalid_message: str | None = None
        if isinstance(item, (WaiverException, ThresholdOverrideException)):
            if item.target_requirement_id not in node_ids:
                invalid_message = "Exception targets an unknown requirement."
        elif isinstance(item, SubstitutionException):
            if item.target_requirement_id not in node_ids:
                invalid_message = "Substitution targets an unknown requirement."
            elif item.evidence_id is not None and item.evidence_id not in evidence_ids:
                invalid_message = "Substitution references unknown raw evidence."
        elif isinstance(item, ExclusionException):
            if item.target_requirement_id is not None and item.target_requirement_id not in node_ids:
                invalid_message = "Exclusion targets an unknown requirement."
            elif item.evidence_id is not None and item.evidence_id not in evidence_ids:
                invalid_message = "Exclusion references unknown raw evidence."
        elif isinstance(item, EvidenceReclassificationException):
            if item.evidence_id not in evidence_ids:
                invalid_message = "Reclassification references unknown raw evidence."
        elif isinstance(item, SharingPermissionException):
            if item.evidence_id is not None and item.evidence_id not in evidence_ids:
                invalid_message = "Sharing permission references unknown raw evidence."
        elif isinstance(item, ForcedAssignmentException):
            if item.target_requirement_id not in node_ids:
                invalid_message = "Forced assignment targets an unknown requirement."
            elif item.evidence_id not in evidence_ids:
                invalid_message = "Forced assignment references unknown raw evidence."

        if invalid_message is not None:
            diagnostics.append(
                Diagnostic(
                    code="EXC-E001",
                    severity=Severity.ERROR,
                    message=invalid_message,
                    entity_refs=(item.exception_id,),
                )
            )
            facts.append(
                AppliedExceptionFact(
                    exception_id=item.exception_id,
                    operation=item.operation,
                    status="invalid",
                    message=invalid_message,
                )
            )
            continue

        if isinstance(item, WaiverException):
            waivers.append(item)
        elif isinstance(item, ThresholdOverrideException):
            key = (item.target_requirement_id, item.field)
            conflict_sources.setdefault(key, []).append(item.exception_id)
            threshold_overrides[item.target_requirement_id] = item
        elif isinstance(item, EvidenceReclassificationException):
            fields = ("course_id", "status", "grade", "units_earned", "residency", "origin")
            for field in fields:
                if getattr(item, field) is not None:
                    conflict_sources.setdefault((item.evidence_id, field), []).append(item.exception_id)
            previous = reclassifications.get(item.evidence_id)
            if previous is None:
                reclassifications[item.evidence_id] = item
            else:
                updates = {
                    field: getattr(item, field)
                    if getattr(item, field) is not None
                    else getattr(previous, field)
                    for field in fields
                }
                reclassifications[item.evidence_id] = item.model_copy(update=updates)
        elif isinstance(item, SubstitutionException):
            substitutions.append(item)
        elif isinstance(item, ExclusionException):
            exclusions.append(item)
        elif isinstance(item, SharingPermissionException):
            sharing.append(item)
        elif isinstance(item, ForcedAssignmentException):
            forced.append(item)
        elif isinstance(item, CatalogOverrideException):
            catalogs.append(item)

        facts.append(
            AppliedExceptionFact(
                exception_id=item.exception_id,
                operation=item.operation,
                status="applied",
                message=f"Applied {item.operation.value} exception.",
                entity_refs=tuple(
                    value
                    for value in (
                        getattr(item, "target_requirement_id", None),
                        getattr(item, "evidence_id", None),
                        getattr(item, "course_id", None),
                    )
                    if value is not None
                ),
            )
        )

    for (target, field), sources in sorted(conflict_sources.items()):
        if len(sources) <= 1:
            continue
        diagnostics.append(
            Diagnostic(
                code="EXC-W002",
                severity=Severity.WARNING,
                message=(
                    "Multiple active exceptions modify the same semantic field; "
                    "priority and stable exception identity determined precedence."
                ),
                entity_refs=(target, field, *sources),
                details={"winner": sources[-1]},
            )
        )

    effective_root = _update_node(program.root, threshold_overrides)
    effective_program = program.model_copy(update={"root": effective_root})

    effective_items = []
    for item in evidence.items:
        override = reclassifications.get(item.evidence_id)
        if override is None:
            effective_items.append(item)
            continue
        updates = {
            field: value
            for field, value in {
                "course_id": override.course_id,
                "status": override.status,
                "grade": override.grade,
                "units_earned": override.units_earned,
                "residency": override.residency,
                "origin": override.origin,
            }.items()
            if value is not None
        }
        effective_items.append(item.model_copy(update=updates))
    effective_evidence = evidence.model_copy(update={"items": tuple(effective_items)})

    payload = {
        "context": context,
        "base_program": program,
        "effective_program": effective_program,
        "base_evidence": evidence,
        "effective_evidence": effective_evidence,
        "exception_set": exception_set,
        "waivers": waivers,
        "substitutions": substitutions,
        "exclusions": exclusions,
        "sharing": sharing,
        "forced": forced,
        "catalogs": catalogs,
        "facts": facts,
        "diagnostics": diagnostics,
    }
    return ExceptionOverlayArtifact(
        context=context,
        base_program=program,
        effective_program=effective_program,
        base_evidence=evidence,
        effective_evidence=effective_evidence,
        exception_set=exception_set,
        waived_requirement_ids=tuple(sorted(item.target_requirement_id for item in waivers)),
        substitutions=tuple(sorted(substitutions, key=lambda item: item.exception_id)),
        exclusions=tuple(sorted(exclusions, key=lambda item: item.exception_id)),
        sharing_permissions=tuple(sorted(sharing, key=lambda item: item.exception_id)),
        forced_assignments=tuple(sorted(forced, key=lambda item: item.exception_id)),
        catalog_overrides=tuple(sorted(catalogs, key=lambda item: item.exception_id)),
        facts=tuple(facts),
        diagnostics=tuple(diagnostics),
        semantic_fingerprint=semantic_fingerprint(payload),
    )
