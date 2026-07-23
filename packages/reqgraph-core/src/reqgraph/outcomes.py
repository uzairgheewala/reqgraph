from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum

from pydantic import Field

from reqgraph.aggregates import measure_aggregate
from reqgraph.common import FrozenModel
from reqgraph.eligibility import EligibilityGraph, EligibilityState
from reqgraph.evidence import AttemptStatus
from reqgraph.requirements import (
    AllOfNode,
    AnyOfNode,
    AtLeastNode,
    AtMostNode,
    CourseCountNode,
    CreditMinimumNode,
    DistinctCountNode,
    ExactlyNode,
    GpaMinimumNode,
    RequirementNode,
)


class OutcomeStatus(StrEnum):
    SATISFIED = "satisfied"
    UNSATISFIED = "unsatisfied"
    INDETERMINATE = "indeterminate"
    PROVISIONALLY_SATISFIED = "provisionally_satisfied"
    INVALID_PROGRAM = "invalid_program"


class ExplanationFact(FrozenModel):
    code: str
    message: str
    entity_refs: tuple[str, ...] = ()
    rule_refs: tuple[str, ...] = ()
    exception_refs: tuple[str, ...] = ()
    details: dict[str, str | float | int | bool | None] = Field(default_factory=dict)


class RequirementOutcome(FrozenModel):
    requirement_id: str
    status: OutcomeStatus
    satisfied_amount: float | None = None
    required_amount: float | None = None
    remaining_amount: float | None = None
    contributing_evidence: tuple[str, ...] = ()
    applied_policy_refs: tuple[str, ...] = ()
    applied_exception_refs: tuple[str, ...] = ()
    facts: tuple[ExplanationFact, ...] = ()
    child_outcomes: tuple["RequirementOutcome", ...] = ()


AssignmentKey = tuple[str, str]


def iter_outcomes(root: RequirementOutcome) -> Iterable[RequirementOutcome]:
    yield root
    for child in root.child_outcomes:
        yield from iter_outcomes(child)


def status_rank(status: OutcomeStatus) -> int:
    return {
        OutcomeStatus.INVALID_PROGRAM: 0,
        OutcomeStatus.UNSATISFIED: 1,
        OutcomeStatus.INDETERMINATE: 2,
        OutcomeStatus.PROVISIONALLY_SATISFIED: 3,
        OutcomeStatus.SATISFIED: 4,
    }[status]


def _edge_map(graph: EligibilityGraph) -> dict[str, list]:
    result: dict[str, list] = {}
    for edge in graph.edges:
        result.setdefault(edge.requirement_id, []).append(edge)
    return result


def _is_aggregate(node: RequirementNode) -> bool:
    return isinstance(node, (CreditMinimumNode, GpaMinimumNode, DistinctCountNode))


def _selected_edges(
    node: RequirementNode,
    graph: EligibilityGraph,
    assignments: frozenset[AssignmentKey] | None,
):
    edges = _edge_map(graph).get(node.node_id, [])
    eligible = [edge for edge in edges if edge.state == EligibilityState.ELIGIBLE]
    if assignments is not None and not _is_aggregate(node):
        eligible = [
            edge
            for edge in eligible
            if (edge.evidence_id, node.node_id) in assignments
        ]
    unknown = [edge for edge in edges if edge.state == EligibilityState.UNKNOWN]
    return eligible, unknown


def _refs(edges) -> tuple[tuple[str, ...], tuple[str, ...]]:
    policies = tuple(sorted({ref for edge in edges for ref in edge.policy_refs}))
    exceptions = tuple(sorted({ref for edge in edges for ref in edge.exception_refs}))
    return policies, exceptions


def _course_subject(graph: EligibilityGraph, course_id: str) -> str:
    course = graph.program.course_map().get(course_id)
    if course is not None and course.subject:
        return course.subject
    return course_id.split(":")[-2] if ":" in course_id else course_id


def _remaining(required: float | None, satisfied: float | None) -> float | None:
    if required is None or satisfied is None:
        return None
    return max(0.0, required - satisfied)


def _waived_outcome(node: RequirementNode, graph: EligibilityGraph) -> RequirementOutcome | None:
    if node.node_id not in graph.waived_requirement_ids:
        return None
    refs = tuple(graph.waiver_exception_map.get(node.node_id, ()))
    return RequirementOutcome(
        requirement_id=node.node_id,
        status=OutcomeStatus.SATISFIED,
        satisfied_amount=1,
        required_amount=1,
        remaining_amount=0,
        applied_exception_refs=refs,
        facts=(
            ExplanationFact(
                code="SATISFIED_BY_WAIVER",
                message="The requirement is satisfied by an approved waiver.",
                entity_refs=(node.node_id,),
                exception_refs=refs,
            ),
        ),
    )


def _aggregate_outcome(node, graph: EligibilityGraph) -> RequirementOutcome:
    measurement = measure_aggregate(node, graph)
    completed = measurement.completed_amount
    total = measurement.total_amount
    required = measurement.required_amount
    status: OutcomeStatus

    if isinstance(node, GpaMinimumNode):
        completed_credits = float(measurement.metadata.get("completed_graded_credits", 0) or 0)
        total_credits = float(measurement.metadata.get("total_graded_credits", 0) or 0)
        if completed_credits >= node.minimum_graded_credits and completed >= required:
            status = OutcomeStatus.SATISFIED
        elif total_credits >= node.minimum_graded_credits and total >= required:
            status = OutcomeStatus.PROVISIONALLY_SATISFIED
        elif measurement.unknown_evidence_ids:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        message = (
            f"Completed GPA is {completed:.3f}; total including provisional evidence is "
            f"{total:.3f}; minimum {required:.3f}."
        )
        code = "GPA"
    else:
        if completed >= required:
            status = OutcomeStatus.SATISFIED
        elif total >= required:
            status = OutcomeStatus.PROVISIONALLY_SATISFIED
        elif measurement.unknown_evidence_ids:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        if isinstance(node, CreditMinimumNode):
            message = (
                f"{total:g} recognized credit(s) found ({completed:g} completed); "
                f"{required:g} required."
            )
            code = "CREDITS"
        else:
            message = (
                f"{total:g} distinct {node.distinct_by} value(s) found "
                f"({completed:g} completed); {required:g} required."
            )
            code = "DISTINCT_COUNT"

    contributing = tuple(sorted({item.evidence_id for item in measurement.contributions}))
    return RequirementOutcome(
        requirement_id=node.node_id,
        status=status,
        satisfied_amount=total,
        required_amount=required,
        remaining_amount=_remaining(required, total),
        contributing_evidence=contributing,
        applied_policy_refs=measurement.policy_refs,
        facts=(
            ExplanationFact(
                code=code,
                message=message,
                entity_refs=(node.node_id, *contributing),
                rule_refs=measurement.policy_refs,
                details={
                    **measurement.metadata,
                    "completed_amount": completed,
                    "total_amount": total,
                    "unknown_count": len(measurement.unknown_evidence_ids),
                },
            ),
        ),
    )


def _leaf_outcome(
    node: RequirementNode,
    graph: EligibilityGraph,
    assignments: frozenset[AssignmentKey] | None,
) -> RequirementOutcome:
    waived = _waived_outcome(node, graph)
    if waived is not None:
        return waived
    if _is_aggregate(node):
        return _aggregate_outcome(node, graph)

    eligible, unknown = _selected_edges(node, graph, assignments)
    evidence_by_id = {item.canonical_id: item for item in graph.evidence}
    policy_refs, exception_refs = _refs(eligible)

    if isinstance(node, CourseCountNode):
        def distinct_key(edge):
            item = evidence_by_id[edge.evidence_id]
            if node.distinct_by == "course":
                return item.course_id
            if node.distinct_by == "subject":
                return _course_subject(graph, item.course_id)
            return edge.evidence_id

        all_keys = {distinct_key(edge) for edge in eligible}
        completed_keys = {
            distinct_key(edge)
            for edge in eligible
            if evidence_by_id[edge.evidence_id].status == AttemptStatus.COMPLETED
        }
        amount = len(all_keys)
        if len(completed_keys) >= node.count:
            status = OutcomeStatus.SATISFIED
        elif amount >= node.count:
            status = OutcomeStatus.PROVISIONALLY_SATISFIED
        elif unknown:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        mode = "assigned" if assignments is not None else "eligible"
        return RequirementOutcome(
            requirement_id=node.node_id,
            status=status,
            satisfied_amount=amount,
            required_amount=node.count,
            remaining_amount=_remaining(node.count, amount),
            contributing_evidence=tuple(sorted(edge.evidence_id for edge in eligible)),
            applied_policy_refs=policy_refs,
            applied_exception_refs=exception_refs,
            facts=(
                ExplanationFact(
                    code="COUNT",
                    message=(
                        f"{amount} {mode} distinct {node.distinct_by} value(s) found; "
                        f"{node.count} required."
                    ),
                    entity_refs=(node.node_id,),
                    rule_refs=policy_refs,
                    exception_refs=exception_refs,
                ),
            ),
        )

    if eligible:
        provisional_ids = {
            item.canonical_id
            for item in graph.evidence
            if item.status in {AttemptStatus.IN_PROGRESS, AttemptStatus.PENDING}
        }
        completed_edges = [edge for edge in eligible if edge.evidence_id not in provisional_ids]
        provisional = not completed_edges
        fact_code = "ASSIGNED_EVIDENCE" if assignments is not None else "ELIGIBLE_EVIDENCE"
        fact_message = (
            "At least one eligible evidence item was assigned."
            if assignments is not None
            else "At least one eligible evidence item was found."
        )
        contributing = tuple(sorted(edge.evidence_id for edge in eligible))
        return RequirementOutcome(
            requirement_id=node.node_id,
            status=(
                OutcomeStatus.PROVISIONALLY_SATISFIED
                if provisional
                else OutcomeStatus.SATISFIED
            ),
            satisfied_amount=1,
            required_amount=1,
            remaining_amount=0,
            contributing_evidence=contributing,
            applied_policy_refs=policy_refs,
            applied_exception_refs=exception_refs,
            facts=(
                ExplanationFact(
                    code=fact_code,
                    message=fact_message,
                    entity_refs=contributing,
                    rule_refs=policy_refs,
                    exception_refs=exception_refs,
                ),
            ),
        )
    if unknown:
        policies, exceptions = _refs(unknown)
        return RequirementOutcome(
            requirement_id=node.node_id,
            status=OutcomeStatus.INDETERMINATE,
            satisfied_amount=0,
            required_amount=1,
            remaining_amount=1,
            applied_policy_refs=policies,
            applied_exception_refs=exceptions,
            facts=(
                ExplanationFact(
                    code="UNKNOWN_ELIGIBILITY",
                    message="Potential evidence exists, but eligibility cannot be established.",
                    entity_refs=tuple(sorted(edge.evidence_id for edge in unknown)),
                    rule_refs=policies,
                    exception_refs=exceptions,
                ),
            ),
        )
    return RequirementOutcome(
        requirement_id=node.node_id,
        status=OutcomeStatus.UNSATISFIED,
        satisfied_amount=0,
        required_amount=1,
        remaining_amount=1,
        facts=(
            ExplanationFact(
                code=(
                    "NO_ASSIGNED_EVIDENCE"
                    if assignments is not None
                    else "NO_ELIGIBLE_EVIDENCE"
                ),
                message=(
                    "No eligible evidence item was assigned."
                    if assignments is not None
                    else "No eligible evidence item was found."
                ),
                entity_refs=(node.node_id,),
            ),
        ),
    )


def _combine(
    node: RequirementNode,
    graph: EligibilityGraph,
    assignments: frozenset[AssignmentKey] | None,
) -> RequirementOutcome:
    waived = _waived_outcome(node, graph)
    if waived is not None:
        return waived
    children = getattr(node, "children", None)
    if children is None:
        return _leaf_outcome(node, graph, assignments)

    child_outcomes = tuple(_combine(child, graph, assignments) for child in children)
    completed_count = sum(child.status == OutcomeStatus.SATISFIED for child in child_outcomes)
    provisional_count = sum(
        child.status == OutcomeStatus.PROVISIONALLY_SATISFIED for child in child_outcomes
    )
    satisfied = completed_count + provisional_count
    indeterminate_count = sum(
        child.status == OutcomeStatus.INDETERMINATE for child in child_outcomes
    )

    if isinstance(node, AllOfNode):
        if completed_count == len(child_outcomes):
            status = OutcomeStatus.SATISFIED
        elif satisfied == len(child_outcomes):
            status = OutcomeStatus.PROVISIONALLY_SATISFIED
        elif indeterminate_count:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        required = len(child_outcomes)
    elif isinstance(node, AnyOfNode):
        if completed_count >= 1:
            status = OutcomeStatus.SATISFIED
        elif provisional_count >= 1:
            status = OutcomeStatus.PROVISIONALLY_SATISFIED
        elif indeterminate_count:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        required = 1
    elif isinstance(node, AtLeastNode):
        if completed_count >= node.count:
            status = OutcomeStatus.SATISFIED
        elif satisfied >= node.count:
            status = OutcomeStatus.PROVISIONALLY_SATISFIED
        elif satisfied + indeterminate_count >= node.count:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        required = node.count
    elif isinstance(node, AtMostNode):
        possible = satisfied + indeterminate_count
        if satisfied > node.count:
            status = OutcomeStatus.UNSATISFIED
        elif possible > node.count:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.SATISFIED
        required = node.count
    elif isinstance(node, ExactlyNode):
        if completed_count == node.count and provisional_count == 0 and indeterminate_count == 0:
            status = OutcomeStatus.SATISFIED
        elif satisfied == node.count and indeterminate_count == 0:
            status = OutcomeStatus.PROVISIONALLY_SATISFIED
        elif indeterminate_count:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        required = node.count
    else:
        return _leaf_outcome(node, graph, assignments)

    policy_refs = tuple(
        sorted({ref for child in child_outcomes for ref in child.applied_policy_refs})
    )
    exception_refs = tuple(
        sorted({ref for child in child_outcomes for ref in child.applied_exception_refs})
    )
    return RequirementOutcome(
        requirement_id=node.node_id,
        status=status,
        satisfied_amount=satisfied,
        required_amount=required,
        remaining_amount=_remaining(required, satisfied),
        child_outcomes=child_outcomes,
        applied_policy_refs=policy_refs,
        applied_exception_refs=exception_refs,
        facts=(
            ExplanationFact(
                code="COMPOSITE",
                message=(
                    f"{completed_count} child requirement(s) are fully satisfied and "
                    f"{provisional_count} are provisional; {required} required."
                ),
                entity_refs=(node.node_id,),
                rule_refs=policy_refs,
                exception_refs=exception_refs,
            ),
        ),
    )


def evaluate_requirement_outcome(
    root: RequirementNode,
    graph: EligibilityGraph,
    assignments: Iterable[AssignmentKey] | None = None,
) -> RequirementOutcome:
    assignment_set = None if assignments is None else frozenset(assignments)
    return _combine(root, graph, assignment_set)
