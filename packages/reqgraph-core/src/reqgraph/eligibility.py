from __future__ import annotations

from enum import StrEnum
from typing import Literal

from reqgraph.common import Diagnostic, FrozenModel, Severity
from reqgraph.evidence import AttemptStatus, CanonicalEvidence, EvidencePolicySet, EvidenceSnapshot
from reqgraph.normalization import normalize_evidence
from reqgraph.requirements import (
    CourseCountNode,
    CourseGroupNode,
    CourseSelectorNode,
    CreditMinimumNode,
    ExactCourseNode,
    RequirementNode,
    RequirementProgramVersion,
    SelectorNode,
)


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


class EligibilityEdge(FrozenModel):
    evidence_id: str
    requirement_id: str
    state: EligibilityState
    facts: tuple[PredicateFact, ...]


class EligibilityGraph(FrozenModel):
    schema_version: Literal["eligibility-graph.v1"] = "eligibility-graph.v1"
    evidence: tuple[CanonicalEvidence, ...]
    requirement_ids: tuple[str, ...]
    edges: tuple[EligibilityEdge, ...]
    diagnostics: tuple[Diagnostic, ...] = ()


def _consuming_leaves(node: RequirementNode) -> list[SelectorNode | CourseCountNode | CreditMinimumNode]:
    if isinstance(node, (ExactCourseNode, CourseSelectorNode, CourseGroupNode, CourseCountNode, CreditMinimumNode)):
        return [node]
    leaves: list[SelectorNode | CourseCountNode | CreditMinimumNode] = []
    for child in getattr(node, "children", ()):
        leaves.extend(_consuming_leaves(child))
    return leaves


def _selector_for(node: SelectorNode | CourseCountNode | CreditMinimumNode) -> SelectorNode | None:
    if isinstance(node, CourseCountNode):
        return node.selector
    if isinstance(node, CreditMinimumNode):
        return node.selector
    return node


def _fact(state: EligibilityState, predicate: str, message: str, actual=None, expected=None) -> PredicateFact:
    return PredicateFact(predicate=predicate, state=state, message=message, actual=actual, expected=expected)


def _evaluate_selector(
    evidence: CanonicalEvidence,
    selector: SelectorNode | None,
    program: RequirementProgramVersion,
    policies: EvidencePolicySet,
) -> tuple[EligibilityState, tuple[PredicateFact, ...]]:
    facts: list[PredicateFact] = []
    if selector is None:
        facts.append(_fact(EligibilityState.ELIGIBLE, "selector", "No selector restricts this aggregate."))
    elif isinstance(selector, ExactCourseNode):
        ok = evidence.course_id == selector.course_id
        facts.append(_fact(EligibilityState.ELIGIBLE if ok else EligibilityState.INELIGIBLE, "course_identity", "Course identity matches." if ok else "Course identity does not match.", evidence.course_id, selector.course_id))
    elif isinstance(selector, CourseGroupNode):
        group = program.group_map().get(selector.group_id)
        ok = group is not None and evidence.course_id in group.course_ids
        facts.append(_fact(EligibilityState.ELIGIBLE if ok else EligibilityState.INELIGIBLE, "course_group", "Course belongs to the group." if ok else "Course does not belong to the group.", evidence.course_id, selector.group_id))
    else:
        course = program.course_map().get(evidence.course_id)
        if course is None:
            facts.append(_fact(EligibilityState.UNKNOWN, "course_metadata", "Course metadata is missing.", evidence.course_id, "catalog course"))
        else:
            subject = course.course_id.split(":")[-2] if ":" in course.course_id else "".join(ch for ch in course.course_id if ch.isalpha())
            number_text = course.course_id.split(":")[-1] if ":" in course.course_id else "".join(ch for ch in course.course_id if ch.isdigit())
            try:
                number = int("".join(ch for ch in number_text if ch.isdigit()))
            except ValueError:
                number = None
            if selector.subjects:
                ok = subject in selector.subjects
                facts.append(_fact(EligibilityState.ELIGIBLE if ok else EligibilityState.INELIGIBLE, "subject", "Subject matches." if ok else "Subject does not match.", subject, ",".join(sorted(selector.subjects))))
            if selector.min_number is not None:
                state = EligibilityState.UNKNOWN if number is None else (EligibilityState.ELIGIBLE if number >= selector.min_number else EligibilityState.INELIGIBLE)
                facts.append(_fact(state, "minimum_number", "Course number satisfies the lower bound." if state == EligibilityState.ELIGIBLE else "Course number does not establish the lower bound.", number, selector.min_number))
            if selector.max_number is not None:
                state = EligibilityState.UNKNOWN if number is None else (EligibilityState.ELIGIBLE if number <= selector.max_number else EligibilityState.INELIGIBLE)
                facts.append(_fact(state, "maximum_number", "Course number satisfies the upper bound." if state == EligibilityState.ELIGIBLE else "Course number does not establish the upper bound.", number, selector.max_number))
            if selector.required_tags:
                ok = selector.required_tags.issubset(course.tags)
                facts.append(_fact(EligibilityState.ELIGIBLE if ok else EligibilityState.INELIGIBLE, "required_tags", "Required tags are present." if ok else "Required tags are missing.", ",".join(sorted(course.tags)), ",".join(sorted(selector.required_tags))))

    constraints = selector.constraints if selector is not None else None
    if constraints is not None:
        if constraints.minimum_grade:
            if evidence.grade is None:
                grade_state = EligibilityState.UNKNOWN
                message = "Grade is missing."
            else:
                comparison = policies.grade_policy.compare(evidence.grade, constraints.minimum_grade)
                grade_state = EligibilityState.UNKNOWN if comparison is None else (EligibilityState.ELIGIBLE if comparison else EligibilityState.INELIGIBLE)
                message = "Grade satisfies the minimum." if comparison else "Grade does not satisfy the minimum." if comparison is False else "Grade scale cannot compare this value."
            facts.append(_fact(grade_state, "minimum_grade", message, evidence.grade, constraints.minimum_grade))
        if constraints.minimum_units is not None:
            if evidence.units_earned is None:
                unit_state = EligibilityState.UNKNOWN
            else:
                unit_state = EligibilityState.ELIGIBLE if evidence.units_earned >= constraints.minimum_units else EligibilityState.INELIGIBLE
            facts.append(_fact(unit_state, "minimum_units", "Earned units satisfy the minimum." if unit_state == EligibilityState.ELIGIBLE else "Earned units do not establish the minimum.", evidence.units_earned, constraints.minimum_units))
        if constraints.allowed_residencies:
            if evidence.residency is None:
                residency_state = EligibilityState.UNKNOWN
            else:
                residency_state = EligibilityState.ELIGIBLE if evidence.residency in constraints.allowed_residencies else EligibilityState.INELIGIBLE
            facts.append(_fact(residency_state, "residency", "Residency is permitted." if residency_state == EligibilityState.ELIGIBLE else "Residency is not established or permitted.", evidence.residency, ",".join(sorted(constraints.allowed_residencies))))

    if evidence.status == AttemptStatus.WITHDRAWN:
        facts.append(_fact(EligibilityState.INELIGIBLE, "attempt_status", "Withdrawn attempts cannot satisfy requirements.", evidence.status.value, "completed or provisional"))
    elif evidence.status == AttemptStatus.FAILED:
        facts.append(_fact(EligibilityState.INELIGIBLE, "attempt_status", "Failed attempts cannot satisfy requirements.", evidence.status.value, "completed or provisional"))
    elif evidence.status in {AttemptStatus.PENDING, AttemptStatus.IN_PROGRESS}:
        state = EligibilityState.UNKNOWN if not policies.allow_in_progress_provisional else EligibilityState.ELIGIBLE
        facts.append(_fact(state, "attempt_status", "Attempt may provisionally contribute." if state == EligibilityState.ELIGIBLE else "Attempt is not complete.", evidence.status.value, "completed"))
    else:
        facts.append(_fact(EligibilityState.ELIGIBLE, "attempt_status", "Attempt is completed.", evidence.status.value, "completed"))

    states = {fact.state for fact in facts}
    if EligibilityState.INELIGIBLE in states:
        overall = EligibilityState.INELIGIBLE
    elif EligibilityState.UNKNOWN in states:
        overall = EligibilityState.UNKNOWN
    else:
        overall = EligibilityState.ELIGIBLE
    return overall, tuple(facts)


def build_eligibility_graph(
    program: RequirementProgramVersion,
    snapshot: EvidenceSnapshot,
    policies: EvidencePolicySet | None = None,
) -> EligibilityGraph:
    policies = policies or EvidencePolicySet()
    normalized = normalize_evidence(snapshot, policies)
    leaves = _consuming_leaves(program.root)
    edges: list[EligibilityEdge] = []
    diagnostics = list(normalized.diagnostics)

    for evidence in normalized.canonical_items:
        for leaf in leaves:
            selector = _selector_for(leaf)
            state, facts = _evaluate_selector(evidence, selector, program, policies)
            edges.append(EligibilityEdge(evidence_id=evidence.canonical_id, requirement_id=leaf.node_id, state=state, facts=facts))

    if not leaves:
        diagnostics.append(Diagnostic(code="ELG-W001", severity=Severity.WARNING, message="Program has no consuming requirement leaves."))

    return EligibilityGraph(
        evidence=normalized.canonical_items,
        requirement_ids=tuple(leaf.node_id for leaf in leaves),
        edges=tuple(edges),
        diagnostics=tuple(diagnostics),
    )
