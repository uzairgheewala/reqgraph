from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field

from reqgraph.common import Diagnostic, FrozenModel, Severity
from reqgraph.evidence import (
    AttemptStatus,
    CanonicalEvidence,
    EvidencePolicySet,
    EvidenceSnapshot,
)
from reqgraph.exceptions import ExceptionOverlayArtifact
from reqgraph.normalization import normalize_evidence
from reqgraph.requirements import (
    CourseCountNode,
    CourseGroupNode,
    CourseSelectorNode,
    CreditMinimumNode,
    DistinctCountNode,
    ExactCourseNode,
    GpaMinimumNode,
    RequirementNode,
    RequirementProgramVersion,
    SelectorNode,
)
from reqgraph.temporal import TemporalContext


class EligibilityState(StrEnum):
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    UNKNOWN = "unknown"


class PredicateFact(FrozenModel):
    predicate: str
    state: EligibilityState
    actual: str | float | None = None
    expected: str | float | None = None
    message: str
    policy_refs: tuple[str, ...] = ()
    exception_refs: tuple[str, ...] = ()


class EligibilityEdge(FrozenModel):
    evidence_id: str
    requirement_id: str
    state: EligibilityState
    facts: tuple[PredicateFact, ...]
    policy_refs: tuple[str, ...] = ()
    exception_refs: tuple[str, ...] = ()


class EligibilityGraph(FrozenModel):
    schema_version: Literal["eligibility-graph.v1"] = "eligibility-graph.v1"
    program: RequirementProgramVersion
    evidence: tuple[CanonicalEvidence, ...]
    requirement_ids: tuple[str, ...]
    edges: tuple[EligibilityEdge, ...]
    effective_policy: EvidencePolicySet = EvidencePolicySet()
    temporal_context: TemporalContext = TemporalContext()
    waived_requirement_ids: tuple[str, ...] = ()
    waiver_exception_map: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    forced_assignment_refs: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


def _consuming_leaves(
    node: RequirementNode,
) -> list[
    SelectorNode | CourseCountNode | CreditMinimumNode | GpaMinimumNode | DistinctCountNode
]:
    if isinstance(
        node,
        (
            ExactCourseNode,
            CourseSelectorNode,
            CourseGroupNode,
            CourseCountNode,
            CreditMinimumNode,
            GpaMinimumNode,
            DistinctCountNode,
        ),
    ):
        return [node]
    leaves: list = []
    for child in getattr(node, "children", ()):
        leaves.extend(_consuming_leaves(child))
    return leaves


def _selector_for(node) -> SelectorNode | None:
    if isinstance(node, (CourseCountNode, CreditMinimumNode, GpaMinimumNode, DistinctCountNode)):
        return node.selector
    return node


def _fact(
    state: EligibilityState,
    predicate: str,
    message: str,
    actual=None,
    expected=None,
    *,
    policy_refs: tuple[str, ...] = (),
    exception_refs: tuple[str, ...] = (),
) -> PredicateFact:
    return PredicateFact(
        predicate=predicate,
        state=state,
        message=message,
        actual=actual,
        expected=expected,
        policy_refs=policy_refs,
        exception_refs=exception_refs,
    )


def _course_subject_number(program: RequirementProgramVersion, evidence: CanonicalEvidence):
    course = program.course_map().get(evidence.course_id)
    if course is None:
        return None, None, None
    subject = course.subject
    number_text = course.number
    if subject is None:
        subject = (
            course.course_id.split(":")[-2]
            if ":" in course.course_id
            else "".join(ch for ch in course.course_id if ch.isalpha())
        )
    if number_text is None:
        number_text = (
            course.course_id.split(":")[-1]
            if ":" in course.course_id
            else "".join(ch for ch in course.course_id if ch.isdigit())
        )
    try:
        number = int("".join(ch for ch in number_text if ch.isdigit()))
    except ValueError:
        number = None
    return course, subject, number


def _evaluate_selector(
    evidence: CanonicalEvidence,
    selector: SelectorNode | None,
    program: RequirementProgramVersion,
    policies: EvidencePolicySet,
    context: TemporalContext,
) -> tuple[EligibilityState, tuple[PredicateFact, ...]]:
    facts: list[PredicateFact] = []
    policy_ref = (f"{policies.policy_id}:{policies.version}",)
    if selector is None:
        facts.append(
            _fact(
                EligibilityState.ELIGIBLE,
                "selector",
                "No selector restricts this aggregate.",
            )
        )
    elif isinstance(selector, ExactCourseNode):
        ok = evidence.course_id == selector.course_id
        facts.append(
            _fact(
                EligibilityState.ELIGIBLE if ok else EligibilityState.INELIGIBLE,
                "course_identity",
                "Course identity matches." if ok else "Course identity does not match.",
                evidence.course_id,
                selector.course_id,
            )
        )
    elif isinstance(selector, CourseGroupNode):
        group = program.group_map().get(selector.group_id)
        ok = group is not None and evidence.course_id in group.course_ids
        facts.append(
            _fact(
                EligibilityState.ELIGIBLE if ok else EligibilityState.INELIGIBLE,
                "course_group",
                "Course belongs to the group." if ok else "Course does not belong to the group.",
                evidence.course_id,
                selector.group_id,
            )
        )
    else:
        course, subject, number = _course_subject_number(program, evidence)
        if course is None:
            facts.append(
                _fact(
                    EligibilityState.UNKNOWN,
                    "course_metadata",
                    "Course metadata is missing.",
                    evidence.course_id,
                    "catalog course",
                )
            )
        else:
            interval_state = (
                EligibilityState.ELIGIBLE
                if course.effective_interval.contains(context.as_of)
                else EligibilityState.INELIGIBLE
            )
            facts.append(
                _fact(
                    interval_state,
                    "course_version_effective",
                    (
                        "Course version is effective for the audit date."
                        if interval_state == EligibilityState.ELIGIBLE
                        else "Course version is not effective for the audit date."
                    ),
                    context.as_of.isoformat(),
                    str(course.effective_interval.model_dump(mode="json")),
                )
            )
            if selector.subjects:
                ok = subject in selector.subjects
                facts.append(
                    _fact(
                        EligibilityState.ELIGIBLE if ok else EligibilityState.INELIGIBLE,
                        "subject",
                        "Subject matches." if ok else "Subject does not match.",
                        subject,
                        ",".join(sorted(selector.subjects)),
                    )
                )
            if selector.min_number is not None:
                state = (
                    EligibilityState.UNKNOWN
                    if number is None
                    else (
                        EligibilityState.ELIGIBLE
                        if number >= selector.min_number
                        else EligibilityState.INELIGIBLE
                    )
                )
                facts.append(
                    _fact(
                        state,
                        "minimum_number",
                        (
                            "Course number satisfies the lower bound."
                            if state == EligibilityState.ELIGIBLE
                            else "Course number does not establish the lower bound."
                        ),
                        number,
                        selector.min_number,
                    )
                )
            if selector.max_number is not None:
                state = (
                    EligibilityState.UNKNOWN
                    if number is None
                    else (
                        EligibilityState.ELIGIBLE
                        if number <= selector.max_number
                        else EligibilityState.INELIGIBLE
                    )
                )
                facts.append(
                    _fact(
                        state,
                        "maximum_number",
                        (
                            "Course number satisfies the upper bound."
                            if state == EligibilityState.ELIGIBLE
                            else "Course number does not establish the upper bound."
                        ),
                        number,
                        selector.max_number,
                    )
                )
            if selector.required_tags:
                ok = selector.required_tags.issubset(course.tags)
                facts.append(
                    _fact(
                        EligibilityState.ELIGIBLE if ok else EligibilityState.INELIGIBLE,
                        "required_tags",
                        "Required tags are present." if ok else "Required tags are missing.",
                        ",".join(sorted(course.tags)),
                        ",".join(sorted(selector.required_tags)),
                    )
                )

    constraints = selector.constraints if selector is not None else None
    minimum_grade = None
    if constraints is not None:
        minimum_grade = constraints.minimum_grade
    if minimum_grade is None and policies.enforce_default_minimum_grade:
        minimum_grade = policies.grade_policy.default_minimum_grade

    if minimum_grade is not None:
        if evidence.grade is None:
            grade_state = EligibilityState.UNKNOWN
            message = "Grade is missing."
        else:
            comparison = policies.grade_policy.compare(evidence.grade, minimum_grade)
            grade_state = (
                EligibilityState.UNKNOWN
                if comparison is None
                else EligibilityState.ELIGIBLE
                if comparison
                else EligibilityState.INELIGIBLE
            )
            message = (
                "Grade satisfies the minimum."
                if comparison
                else "Grade does not satisfy the minimum."
                if comparison is False
                else "Grade scale cannot compare this value."
            )
        facts.append(
            _fact(
                grade_state,
                "minimum_grade",
                message,
                evidence.grade,
                minimum_grade,
                policy_refs=policy_ref,
            )
        )

    if constraints is not None:
        if constraints.minimum_units is not None:
            if evidence.units_earned is None:
                unit_state = EligibilityState.UNKNOWN
            else:
                unit_state = (
                    EligibilityState.ELIGIBLE
                    if evidence.units_earned >= constraints.minimum_units
                    else EligibilityState.INELIGIBLE
                )
            facts.append(
                _fact(
                    unit_state,
                    "minimum_units",
                    (
                        "Earned units satisfy the minimum."
                        if unit_state == EligibilityState.ELIGIBLE
                        else "Earned units do not establish the minimum."
                    ),
                    evidence.units_earned,
                    constraints.minimum_units,
                )
            )
        if constraints.allowed_residencies:
            if evidence.residency is None:
                residency_state = EligibilityState.UNKNOWN
            else:
                residency_state = (
                    EligibilityState.ELIGIBLE
                    if evidence.residency in constraints.allowed_residencies
                    else EligibilityState.INELIGIBLE
                )
            facts.append(
                _fact(
                    residency_state,
                    "residency",
                    (
                        "Residency is permitted."
                        if residency_state == EligibilityState.ELIGIBLE
                        else "Residency is not established or permitted."
                    ),
                    evidence.residency,
                    ",".join(sorted(constraints.allowed_residencies)),
                )
            )
        if constraints.allowed_origins:
            origin_state = (
                EligibilityState.ELIGIBLE
                if evidence.origin.value in constraints.allowed_origins
                else EligibilityState.INELIGIBLE
            )
            facts.append(
                _fact(
                    origin_state,
                    "evidence_origin",
                    (
                        "Evidence origin is permitted."
                        if origin_state == EligibilityState.ELIGIBLE
                        else "Evidence origin is not permitted."
                    ),
                    evidence.origin.value,
                    ",".join(sorted(constraints.allowed_origins)),
                )
            )

    if evidence.status == AttemptStatus.WITHDRAWN:
        facts.append(
            _fact(
                EligibilityState.INELIGIBLE,
                "attempt_status",
                "Withdrawn attempts cannot satisfy requirements.",
                evidence.status.value,
                "completed or provisional",
                policy_refs=policy_ref,
            )
        )
    elif evidence.status == AttemptStatus.FAILED:
        facts.append(
            _fact(
                EligibilityState.INELIGIBLE,
                "attempt_status",
                "Failed attempts cannot satisfy requirements.",
                evidence.status.value,
                "completed or provisional",
                policy_refs=policy_ref,
            )
        )
    elif evidence.status in {AttemptStatus.PENDING, AttemptStatus.IN_PROGRESS}:
        state = (
            EligibilityState.ELIGIBLE
            if policies.allow_in_progress_provisional
            else EligibilityState.UNKNOWN
        )
        facts.append(
            _fact(
                state,
                "attempt_status",
                (
                    "Attempt may provisionally contribute."
                    if state == EligibilityState.ELIGIBLE
                    else "Attempt is not complete."
                ),
                evidence.status.value,
                "completed",
                policy_refs=policy_ref,
            )
        )
    else:
        facts.append(
            _fact(
                EligibilityState.ELIGIBLE,
                "attempt_status",
                "Attempt is completed.",
                evidence.status.value,
                "completed",
                policy_refs=policy_ref,
            )
        )

    states = {fact.state for fact in facts}
    if EligibilityState.INELIGIBLE in states:
        overall = EligibilityState.INELIGIBLE
    elif EligibilityState.UNKNOWN in states:
        overall = EligibilityState.UNKNOWN
    else:
        overall = EligibilityState.ELIGIBLE
    return overall, tuple(facts)


def _matches_raw_or_course(exception, evidence: CanonicalEvidence) -> bool:
    raw_match = (
        getattr(exception, "evidence_id", None) is not None
        and getattr(exception, "evidence_id") in evidence.selected_attempt_ids
    )
    course_match = (
        getattr(exception, "course_id", None) is not None
        and getattr(exception, "course_id") == evidence.course_id
    )
    return raw_match or course_match


def build_eligibility_graph(
    program: RequirementProgramVersion,
    snapshot: EvidenceSnapshot,
    policies: EvidencePolicySet | None = None,
    exception_overlay: ExceptionOverlayArtifact | None = None,
    context: TemporalContext | None = None,
) -> EligibilityGraph:
    policies = policies or EvidencePolicySet()
    context = context or (exception_overlay.context if exception_overlay else TemporalContext())
    if exception_overlay is not None:
        program = exception_overlay.effective_program
        snapshot = exception_overlay.effective_evidence
    normalized = normalize_evidence(snapshot, policies)
    leaves = _consuming_leaves(program.root)
    edges: list[EligibilityEdge] = []
    diagnostics = list(normalized.diagnostics)

    for evidence in normalized.canonical_items:
        for leaf in leaves:
            selector = _selector_for(leaf)
            state, base_facts = _evaluate_selector(
                evidence,
                selector,
                program,
                policies,
                context,
            )
            facts = list(base_facts)
            exception_refs: list[str] = []
            if exception_overlay is not None:
                for exclusion in exception_overlay.exclusions:
                    if (
                        _matches_raw_or_course(exclusion, evidence)
                        and (
                            exclusion.target_requirement_id is None
                            or exclusion.target_requirement_id == leaf.node_id
                        )
                    ):
                        state = EligibilityState.INELIGIBLE
                        exception_refs.append(exclusion.exception_id)
                        facts.append(
                            _fact(
                                EligibilityState.INELIGIBLE,
                                "exception_exclusion",
                                "An approved exception excludes this evidence from the requirement.",
                                exception_refs=(exclusion.exception_id,),
                            )
                        )
                for substitution in exception_overlay.substitutions:
                    if (
                        substitution.target_requirement_id == leaf.node_id
                        and _matches_raw_or_course(substitution, evidence)
                    ):
                        state = EligibilityState.ELIGIBLE
                        exception_refs.append(substitution.exception_id)
                        facts.append(
                            _fact(
                                EligibilityState.ELIGIBLE,
                                "exception_substitution",
                                "An approved substitution makes this evidence eligible.",
                                exception_refs=(substitution.exception_id,),
                            )
                        )
            policy_refs = tuple(
                sorted(
                    {
                        ref
                        for fact in facts
                        for ref in fact.policy_refs
                    }
                )
            )
            edges.append(
                EligibilityEdge(
                    evidence_id=evidence.canonical_id,
                    requirement_id=leaf.node_id,
                    state=state,
                    facts=tuple(facts),
                    policy_refs=policy_refs,
                    exception_refs=tuple(sorted(set(exception_refs))),
                )
            )

    if not leaves:
        diagnostics.append(
            Diagnostic(
                code="ELG-W001",
                severity=Severity.WARNING,
                message="Program has no consuming requirement leaves.",
            )
        )

    return EligibilityGraph(
        program=program,
        evidence=normalized.canonical_items,
        requirement_ids=tuple(leaf.node_id for leaf in leaves),
        edges=tuple(edges),
        effective_policy=policies,
        temporal_context=context,
        waived_requirement_ids=(
            exception_overlay.waived_requirement_ids if exception_overlay else ()
        ),
        waiver_exception_map=(
            {
                requirement_id: tuple(
                    sorted(
                        item.exception_id
                        for item in exception_overlay.exception_set.exceptions
                        if getattr(item, "kind", None) == "waiver"
                        and getattr(item, "target_requirement_id", None) == requirement_id
                        and item.effective_interval.contains(context.as_of)
                    )
                )
                for requirement_id in exception_overlay.waived_requirement_ids
            }
            if exception_overlay
            else {}
        ),
        forced_assignment_refs=(
            tuple(item.exception_id for item in exception_overlay.forced_assignments)
            if exception_overlay
            else ()
        ),
        diagnostics=tuple(diagnostics),
    )


__all__ = [
    "EligibilityEdge",
    "EligibilityGraph",
    "EligibilityState",
    "PredicateFact",
    "build_eligibility_graph",
]
