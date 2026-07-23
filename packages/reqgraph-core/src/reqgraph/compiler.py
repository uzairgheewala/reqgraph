from __future__ import annotations

from collections import Counter
from typing import Any, Literal

import yaml
from pydantic import ValidationError

from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import (
    ArtifactStatus,
    Diagnostic,
    FrozenModel,
    Severity,
    SourcePosition,
    SourceSpan,
)
from reqgraph.requirements import (
    AllOfNode,
    AnyOfNode,
    AtLeastNode,
    AtMostNode,
    CourseCountNode,
    CourseGroupNode,
    CreditMinimumNode,
    DistinctCountNode,
    ExactCourseNode,
    ExactlyNode,
    GpaMinimumNode,
    RequirementNode,
    RequirementProgramVersion,
)


class CompilerCapabilities(FrozenModel):
    node_kinds: frozenset[str]
    scopes: frozenset[str] = frozenset()
    consumption_dimensions: frozenset[str] = frozenset()
    uses_nested_composition: bool = False
    uses_course_groups: bool = False
    uses_cardinality: bool = False
    uses_credit_aggregation: bool = False
    uses_gpa_aggregation: bool = False
    uses_distinct_aggregation: bool = False
    uses_multiple_scopes: bool = False
    uses_temporal_versions: bool = False
    requires_allocation_backend: bool = False


class CompilationArtifact(FrozenModel):
    schema_version: Literal["compilation-artifact.v1"] = "compilation-artifact.v1"
    status: ArtifactStatus
    diagnostics: tuple[Diagnostic, ...]
    normalized_program: RequirementProgramVersion | None = None
    capabilities: CompilerCapabilities | None = None
    semantic_fingerprint: str | None = None


class ParsedDocument(FrozenModel):
    data: dict[str, Any] | None
    diagnostics: tuple[Diagnostic, ...]


def parse_document(source: str, fmt: str = "yaml", source_name: str = "<memory>") -> ParsedDocument:
    try:
        if fmt not in {"yaml", "json"}:
            return ParsedDocument(
                data=None,
                diagnostics=(
                    Diagnostic(
                        code="DOC-E001",
                        severity=Severity.ERROR,
                        message=f"Unsupported format: {fmt}",
                    ),
                ),
            )
        data = yaml.safe_load(source)
        if not isinstance(data, dict):
            return ParsedDocument(
                data=None,
                diagnostics=(
                    Diagnostic(
                        code="DOC-E002",
                        severity=Severity.ERROR,
                        message="Document root must be an object.",
                    ),
                ),
            )
        return ParsedDocument(data=data, diagnostics=())
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        span = None
        if mark is not None:
            span = SourceSpan(
                source_name=source_name,
                start=SourcePosition(line=mark.line + 1, column=mark.column + 1),
            )
        return ParsedDocument(
            data=None,
            diagnostics=(
                Diagnostic(
                    code="DOC-E003",
                    severity=Severity.ERROR,
                    message=str(exc),
                    source=span,
                ),
            ),
        )


def walk_requirements(node: RequirementNode):
    yield node
    children = getattr(node, "children", ())
    for child in children:
        yield from walk_requirements(child)
    selector = getattr(node, "selector", None)
    if selector is not None:
        yield selector


def _normalize(node: RequirementNode) -> RequirementNode:
    if isinstance(node, (AllOfNode, AnyOfNode)):
        normalized_children = [_normalize(child) for child in node.children]
        flattened: list[RequirementNode] = []
        for child in normalized_children:
            if type(child) is type(node):
                flattened.extend(child.children)
            else:
                flattened.append(child)
        flattened.sort(key=lambda child: child.node_id)
        return node.model_copy(update={"children": tuple(flattened)})
    if isinstance(node, (AtLeastNode, AtMostNode, ExactlyNode)):
        children = tuple(
            sorted(
                (_normalize(child) for child in node.children),
                key=lambda child: child.node_id,
            )
        )
        return node.model_copy(update={"children": children})
    selector = getattr(node, "selector", None)
    if selector is not None:
        return node.model_copy(update={"selector": _normalize(selector)})
    return node


def _semantic_diagnostics(program: RequirementProgramVersion) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    nodes = list(walk_requirements(program.root))
    ids = [node.node_id for node in nodes]
    duplicates = [node_id for node_id, count in Counter(ids).items() if count > 1]
    for node_id in sorted(duplicates):
        diagnostics.append(
            Diagnostic(
                code="REQ-E001",
                severity=Severity.ERROR,
                message=f"Duplicate requirement node ID: {node_id}",
                entity_refs=(node_id,),
            )
        )

    course_ids = [course.course_id for course in program.courses]
    for course_id, count in Counter(course_ids).items():
        if count > 1:
            diagnostics.append(
                Diagnostic(
                    code="CAT-E001",
                    severity=Severity.ERROR,
                    message=f"Duplicate course ID: {course_id}",
                    entity_refs=(course_id,),
                )
            )

    group_ids = [group.group_id for group in program.groups]
    for group_id, count in Counter(group_ids).items():
        if count > 1:
            diagnostics.append(
                Diagnostic(
                    code="GRP-E001",
                    severity=Severity.ERROR,
                    message=f"Duplicate course group ID: {group_id}",
                    entity_refs=(group_id,),
                )
            )

    group_map = program.group_map()
    course_map = program.course_map()
    for group in program.groups:
        unknown = sorted(course for course in group.course_ids if course not in course_map)
        if unknown:
            diagnostics.append(
                Diagnostic(
                    code="GRP-E002",
                    severity=Severity.ERROR,
                    message=(
                        f"Group {group.group_id} references unknown courses: "
                        f"{', '.join(unknown)}"
                    ),
                    entity_refs=(group.group_id, *unknown),
                )
            )

    for course in program.courses:
        if (
            course.effective_interval.valid_from is not None
            and program.effective_interval.valid_until is not None
            and course.effective_interval.valid_from > program.effective_interval.valid_until
        ):
            diagnostics.append(
                Diagnostic(
                    code="CAT-W002",
                    severity=Severity.WARNING,
                    message="Course version becomes effective after the program version ends.",
                    entity_refs=(course.course_id,),
                )
            )

    for node in nodes:
        if isinstance(node, ExactCourseNode) and node.course_id not in course_map:
            diagnostics.append(
                Diagnostic(
                    code="REQ-E004",
                    severity=Severity.ERROR,
                    message=f"Unknown catalog course: {node.course_id}",
                    entity_refs=(node.node_id, node.course_id),
                )
            )
        if isinstance(node, CourseGroupNode) and node.group_id not in group_map:
            diagnostics.append(
                Diagnostic(
                    code="REQ-E002",
                    severity=Severity.ERROR,
                    message=f"Unknown course group: {node.group_id}",
                    entity_refs=(node.node_id, node.group_id),
                )
            )
        if isinstance(node, (AtLeastNode, ExactlyNode)) and node.count > len(node.children):
            diagnostics.append(
                Diagnostic(
                    code="REQ-E003",
                    severity=Severity.ERROR,
                    message=(
                        f"{node.kind} count {node.count} exceeds child count "
                        f"{len(node.children)}."
                    ),
                    entity_refs=(node.node_id,),
                )
            )
        if isinstance(node, AtMostNode) and node.count > len(node.children):
            diagnostics.append(
                Diagnostic(
                    code="REQ-W001",
                    severity=Severity.WARNING,
                    message=(
                        f"at_most count {node.count} is greater than child count and is "
                        "therefore nonbinding."
                    ),
                    entity_refs=(node.node_id,),
                )
            )
        if isinstance(node, (CourseCountNode, DistinctCountNode)) and node.count == 0:
            diagnostics.append(
                Diagnostic(
                    code="REQ-I001",
                    severity=Severity.INFO,
                    message="Zero-count requirement is always satisfied.",
                    entity_refs=(node.node_id,),
                )
            )
        if isinstance(node, CreditMinimumNode) and node.credits == 0:
            diagnostics.append(
                Diagnostic(
                    code="REQ-I002",
                    severity=Severity.INFO,
                    message="Zero-credit requirement is always satisfied.",
                    entity_refs=(node.node_id,),
                )
            )
        if isinstance(node, GpaMinimumNode) and node.minimum_graded_credits == 0:
            diagnostics.append(
                Diagnostic(
                    code="REQ-I003",
                    severity=Severity.INFO,
                    message=(
                        "GPA requirement has no minimum graded-credit floor; any nonzero "
                        "graded evidence may establish the GPA."
                    ),
                    entity_refs=(node.node_id,),
                )
            )
    return diagnostics


def _capabilities(program: RequirementProgramVersion) -> CompilerCapabilities:
    nodes = list(walk_requirements(program.root))
    kinds = frozenset(node.kind for node in nodes)
    exclusive_kinds = {"exact_course", "course_selector", "course_group", "course_count"}
    leaf_nodes = [node for node in nodes if node.kind in exclusive_kinds]
    scopes = frozenset(node.scope_id for node in nodes if node.kind in exclusive_kinds)
    dimensions = frozenset(
        node.consumption_dimension for node in nodes if node.kind in exclusive_kinds
    )
    return CompilerCapabilities(
        node_kinds=kinds,
        scopes=scopes,
        consumption_dimensions=dimensions,
        uses_nested_composition=any(hasattr(node, "children") for node in nodes),
        uses_course_groups="course_group" in kinds,
        uses_cardinality=bool(
            kinds & {"at_least", "at_most", "exactly", "course_count", "distinct_count"}
        ),
        uses_credit_aggregation="credit_minimum" in kinds,
        uses_gpa_aggregation="gpa_minimum" in kinds,
        uses_distinct_aggregation="distinct_count" in kinds,
        uses_multiple_scopes=len(scopes) > 1,
        uses_temporal_versions=(
            program.effective_interval.valid_from is not None
            or program.effective_interval.valid_until is not None
            or any(
                course.effective_interval.valid_from is not None
                or course.effective_interval.valid_until is not None
                for course in program.courses
            )
        ),
        requires_allocation_backend=len(leaf_nodes) > 1,
    )


def compile_program(data: dict[str, Any] | RequirementProgramVersion) -> CompilationArtifact:
    try:
        program = (
            data
            if isinstance(data, RequirementProgramVersion)
            else RequirementProgramVersion.model_validate(data)
        )
    except ValidationError as exc:
        diagnostics = tuple(
            Diagnostic(
                code="REQ-E000",
                severity=Severity.ERROR,
                message=error["msg"],
                source=SourceSpan(
                    json_path="/" + "/".join(str(part) for part in error["loc"])
                ),
                details={"type": error["type"]},
            )
            for error in exc.errors()
        )
        return CompilationArtifact(status=ArtifactStatus.INVALID, diagnostics=diagnostics)

    diagnostics = _semantic_diagnostics(program)
    if any(item.severity == Severity.ERROR for item in diagnostics):
        return CompilationArtifact(
            status=ArtifactStatus.INVALID,
            diagnostics=tuple(diagnostics),
        )

    normalized = program.model_copy(update={"root": _normalize(program.root)})
    capabilities = _capabilities(normalized)
    return CompilationArtifact(
        status=ArtifactStatus.VALID,
        diagnostics=tuple(diagnostics),
        normalized_program=normalized,
        capabilities=capabilities,
        semantic_fingerprint=semantic_fingerprint(normalized),
    )


__all__ = [
    "CompilationArtifact",
    "CompilerCapabilities",
    "ParsedDocument",
    "compile_program",
    "parse_document",
    "walk_requirements",
]
