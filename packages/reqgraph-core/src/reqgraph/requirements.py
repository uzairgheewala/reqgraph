from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import Field, model_validator

from reqgraph.common import FrozenModel, SemanticId, SourceSpan, VersionId


class CourseIdentity(FrozenModel):
    course_id: SemanticId
    subject: str
    number: str


class CourseVersion(FrozenModel):
    course_id: SemanticId
    version: VersionId = "1"
    title: str | None = None
    units: float = Field(default=0, ge=0)
    level: int | None = None
    tags: frozenset[str] = frozenset()
    residency: str | None = None


class EvidenceConstraints(FrozenModel):
    minimum_grade: str | None = None
    minimum_units: float | None = Field(default=None, ge=0)
    allowed_residencies: frozenset[str] = frozenset()


class NodeBase(FrozenModel):
    node_id: SemanticId
    label: str | None = None
    description: str | None = None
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
    children: tuple["RequirementNode", ...]


class AnyOfNode(NodeBase):
    kind: Literal["any_of"] = "any_of"
    children: tuple["RequirementNode", ...]


class AtLeastNode(NodeBase):
    kind: Literal["at_least"] = "at_least"
    count: int = Field(ge=0)
    children: tuple["RequirementNode", ...]


class AtMostNode(NodeBase):
    kind: Literal["at_most"] = "at_most"
    count: int = Field(ge=0)
    children: tuple["RequirementNode", ...]


class ExactlyNode(NodeBase):
    kind: Literal["exactly"] = "exactly"
    count: int = Field(ge=0)
    children: tuple["RequirementNode", ...]


class CourseCountNode(NodeBase):
    kind: Literal["course_count"] = "course_count"
    count: int = Field(ge=0)
    selector: SelectorNode
    distinct_by: Literal["course", "attempt"] = "course"


class CreditMinimumNode(NodeBase):
    kind: Literal["credit_minimum"] = "credit_minimum"
    credits: float = Field(ge=0)
    selector: SelectorNode | None = None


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
    courses: tuple[CourseVersion, ...] = ()
    groups: tuple[CourseGroup, ...] = ()
    root: RequirementNode

    def course_map(self) -> dict[str, CourseVersion]:
        return {course.course_id: course for course in self.courses}

    def group_map(self) -> dict[str, CourseGroup]:
        return {group.group_id: group for group in self.groups}
