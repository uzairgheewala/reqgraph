from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Union

from pydantic import Field, model_validator

from reqgraph.common import FrozenModel, SemanticId, SourceSpan, VersionId
from reqgraph.temporal import EffectiveInterval


class CourseIdentity(FrozenModel):
    course_id: SemanticId
    subject: str
    number: str


class CourseVersion(FrozenModel):
    course_id: SemanticId
    version: VersionId = "1"
    title: str | None = None
    subject: str | None = None
    number: str | None = None
    units: float = Field(default=0, ge=0)
    level: int | None = None
    tags: frozenset[str] = frozenset()
    residency: str | None = None
    effective_interval: EffectiveInterval = EffectiveInterval()


class EvidenceConstraints(FrozenModel):
    minimum_grade: str | None = None
    minimum_units: float | None = Field(default=None, ge=0)
    allowed_residencies: frozenset[str] = frozenset()
    allowed_origins: frozenset[str] = frozenset()


class NodeBase(FrozenModel):
    node_id: SemanticId
    label: str | None = None
    description: str | None = None
    scope_id: SemanticId = "program"
    consumption_dimension: SemanticId = "exclusive_slot"
    priority_weight: int = Field(default=1, ge=0)
    source: SourceSpan | None = None


class ExactCourseNode(NodeBase):
    kind: Literal["exact_course"] = "exact_course"
    course_id: SemanticId
    constraints: EvidenceConstraints = EvidenceConstraints()


class CourseSelectorNode(NodeBase):
    kind: Literal["course_selector"] = "course_selector"
    subjects: frozenset[str] = frozenset()
    min_number: int | None = None
    max_number: int | None = None
    required_tags: frozenset[str] = frozenset()
    constraints: EvidenceConstraints = EvidenceConstraints()

    @model_validator(mode="after")
    def validate_range(self) -> "CourseSelectorNode":
        if self.min_number is not None and self.max_number is not None:
            if self.min_number > self.max_number:
                raise ValueError("min_number must be <= max_number")
        return self


class CourseGroupNode(NodeBase):
    kind: Literal["course_group"] = "course_group"
    group_id: SemanticId
    constraints: EvidenceConstraints = EvidenceConstraints()


SelectorNode = Annotated[
    Union[ExactCourseNode, CourseSelectorNode, CourseGroupNode],
    Field(discriminator="kind"),
]


class AllOfNode(NodeBase):
    kind: Literal["all_of"] = "all_of"
    consumption_dimension: SemanticId = "composite"
    children: tuple["RequirementNode", ...]


class AnyOfNode(NodeBase):
    kind: Literal["any_of"] = "any_of"
    consumption_dimension: SemanticId = "composite"
    children: tuple["RequirementNode", ...]


class AtLeastNode(NodeBase):
    kind: Literal["at_least"] = "at_least"
    consumption_dimension: SemanticId = "composite"
    count: int = Field(ge=0)
    children: tuple["RequirementNode", ...]


class AtMostNode(NodeBase):
    kind: Literal["at_most"] = "at_most"
    consumption_dimension: SemanticId = "composite"
    count: int = Field(ge=0)
    children: tuple["RequirementNode", ...]


class ExactlyNode(NodeBase):
    kind: Literal["exactly"] = "exactly"
    consumption_dimension: SemanticId = "composite"
    count: int = Field(ge=0)
    children: tuple["RequirementNode", ...]


class CourseCountNode(NodeBase):
    kind: Literal["course_count"] = "course_count"
    count: int = Field(ge=0)
    selector: SelectorNode
    distinct_by: Literal["course", "attempt", "subject"] = "course"


class CreditMinimumNode(NodeBase):
    kind: Literal["credit_minimum"] = "credit_minimum"
    consumption_dimension: SemanticId = "credit_aggregate"
    credits: float = Field(ge=0)
    selector: SelectorNode | None = None
    credit_kind: SemanticId = "earned"


class GpaMinimumNode(NodeBase):
    kind: Literal["gpa_minimum"] = "gpa_minimum"
    consumption_dimension: SemanticId = "gpa_aggregate"
    minimum_gpa: float = Field(ge=0, le=5)
    selector: SelectorNode | None = None
    minimum_graded_credits: float = Field(default=0, ge=0)


class DistinctCountNode(NodeBase):
    kind: Literal["distinct_count"] = "distinct_count"
    consumption_dimension: SemanticId = "distinct_aggregate"
    count: int = Field(ge=0)
    selector: SelectorNode | None = None
    distinct_by: Literal["course", "attempt", "subject", "residency", "origin"] = "course"


RequirementNode = Annotated[
    Union[
        ExactCourseNode,
        CourseSelectorNode,
        CourseGroupNode,
        AllOfNode,
        AnyOfNode,
        AtLeastNode,
        AtMostNode,
        ExactlyNode,
        CourseCountNode,
        CreditMinimumNode,
        GpaMinimumNode,
        DistinctCountNode,
    ],
    Field(discriminator="kind"),
]

AllOfNode.model_rebuild()
AnyOfNode.model_rebuild()
AtLeastNode.model_rebuild()
AtMostNode.model_rebuild()
ExactlyNode.model_rebuild()


class CourseGroup(FrozenModel):
    group_id: SemanticId
    label: str | None = None
    course_ids: frozenset[SemanticId]


class RequirementProgramVersion(FrozenModel):
    schema_version: Literal["requirement-program.v1"] = "requirement-program.v1"
    program_id: SemanticId
    version: VersionId
    title: str
    catalog_id: SemanticId | None = None
    published_at: datetime | None = None
    effective_interval: EffectiveInterval = EffectiveInterval()
    courses: tuple[CourseVersion, ...] = ()
    groups: tuple[CourseGroup, ...] = ()
    root: RequirementNode

    def course_map(self) -> dict[str, CourseVersion]:
        return {course.course_id: course for course in self.courses}

    def group_map(self) -> dict[str, CourseGroup]:
        return {group.group_id: group for group in self.groups}
