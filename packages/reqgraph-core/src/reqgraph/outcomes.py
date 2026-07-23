from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum

from pydantic import Field

from reqgraph.common import FrozenModel
from reqgraph.eligibility import EligibilityGraph, EligibilityState
from reqgraph.requirements import (
    AllOfNode,
    AnyOfNode,
    AtLeastNode,
    AtMostNode,
    CourseCountNode,
    CreditMinimumNode,
    ExactlyNode,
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
    details: dict[str, str | float | int | bool | None] = Field(default_factory=dict)


class RequirementOutcome(FrozenModel):
    requirement_id: str
    status: OutcomeStatus
    satisfied_amount: float | None = None
    required_amount: float | None = None
    contributing_evidence: tuple[str, ...] = ()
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


def _selected_edges(
    node: RequirementNode,
    graph: EligibilityGraph,
    assignments: frozenset[AssignmentKey] | None,
):
    edges = _edge_map(graph).get(node.node_id, [])
    eligible = [edge for edge in edges if edge.state == EligibilityState.ELIGIBLE]
    if assignments is not None and not isinstance(node, CreditMinimumNode):
        eligible = [edge for edge in eligible if (edge.evidence_id, node.node_id) in assignments]
    unknown = [edge for edge in edges if edge.state == EligibilityState.UNKNOWN]
    return eligible, unknown


def _leaf_outcome(
    node: RequirementNode,
    graph: EligibilityGraph,
    assignments: frozenset[AssignmentKey] | None,
) -> RequirementOutcome:
    eligible, unknown = _selected_edges(node, graph, assignments)
    evidence_by_id = {item.canonical_id: item for item in graph.evidence}

    if isinstance(node, CourseCountNode):
        def distinct_key(edge):
            item = evidence_by_id[edge.evidence_id]
            return item.course_id if node.distinct_by == "course" else edge.evidence_id

        all_keys = {distinct_key(edge) for edge in eligible}
        completed_keys = {
            distinct_key(edge)
            for edge in eligible
            if evidence_by_id[edge.evidence_id].status.value == "completed"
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
            contributing_evidence=tuple(sorted(edge.evidence_id for edge in eligible)),
            facts=(
                ExplanationFact(
                    code="COUNT",
                    message=f"{amount} {mode} distinct {node.distinct_by} value(s) found; {node.count} required.",
                    entity_refs=(node.node_id,),
                ),
            ),
        )

    if isinstance(node, CreditMinimumNode):
        credits = sum((evidence_by_id[edge.evidence_id].units_earned or 0) for edge in eligible)
        completed_credits = sum(
            (evidence_by_id[edge.evidence_id].units_earned or 0)
            for edge in eligible
            if evidence_by_id[edge.evidence_id].status.value == "completed"
        )
        if completed_credits >= node.credits:
            status = OutcomeStatus.SATISFIED
        elif credits >= node.credits:
            status = OutcomeStatus.PROVISIONALLY_SATISFIED
        elif unknown:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        return RequirementOutcome(
            requirement_id=node.node_id,
            status=status,
            satisfied_amount=credits,
            required_amount=node.credits,
            contributing_evidence=tuple(sorted(edge.evidence_id for edge in eligible)),
            facts=(
                ExplanationFact(
                    code="CREDITS",
                    message=(
                        f"{credits:g} eligible credit(s) found ({completed_credits:g} completed); "
                        f"{node.credits:g} required."
                    ),
                    entity_refs=(node.node_id,),
                ),
            ),
        )

    if eligible:
        provisional_ids = {
            item.canonical_id
            for item in graph.evidence
            if item.status.value in {"in_progress", "pending"}
        }
        provisional = all(edge.evidence_id in provisional_ids for edge in eligible)
        fact_code = "ASSIGNED_EVIDENCE" if assignments is not None else "ELIGIBLE_EVIDENCE"
        fact_message = (
            "At least one eligible evidence item was assigned."
            if assignments is not None
            else "At least one eligible evidence item was found."
        )
        return RequirementOutcome(
            requirement_id=node.node_id,
            status=(
                OutcomeStatus.PROVISIONALLY_SATISFIED
                if provisional
                else OutcomeStatus.SATISFIED
            ),
            satisfied_amount=1,
            required_amount=1,
            contributing_evidence=tuple(sorted(edge.evidence_id for edge in eligible)),
            facts=(
                ExplanationFact(
                    code=fact_code,
                    message=fact_message,
                    entity_refs=tuple(sorted(edge.evidence_id for edge in eligible)),
                ),
            ),
        )
    if unknown:
        return RequirementOutcome(
            requirement_id=node.node_id,
            status=OutcomeStatus.INDETERMINATE,
            satisfied_amount=0,
            required_amount=1,
            facts=(
                ExplanationFact(
                    code="UNKNOWN_ELIGIBILITY",
                    message="Potential evidence exists, but eligibility cannot be established.",
                    entity_refs=tuple(sorted(edge.evidence_id for edge in unknown)),
                ),
            ),
        )
    return RequirementOutcome(
        requirement_id=node.node_id,
        status=OutcomeStatus.UNSATISFIED,
        satisfied_amount=0,
        required_amount=1,
        facts=(
            ExplanationFact(
                code="NO_ASSIGNED_EVIDENCE" if assignments is not None else "NO_ELIGIBLE_EVIDENCE",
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
    children = getattr(node, "children", None)
    if children is None:
        return _leaf_outcome(node, graph, assignments)

    child_outcomes = tuple(_combine(child, graph, assignments) for child in children)
    satisfied = sum(
        child.status in {OutcomeStatus.SATISFIED, OutcomeStatus.PROVISIONALLY_SATISFIED}
        for child in child_outcomes
    )
    indeterminate_count = sum(
        child.status == OutcomeStatus.INDETERMINATE for child in child_outcomes
    )
    provisional = any(
        child.status == OutcomeStatus.PROVISIONALLY_SATISFIED for child in child_outcomes
    )

    if isinstance(node, AllOfNode):
        if satisfied == len(child_outcomes):
            status = (
                OutcomeStatus.PROVISIONALLY_SATISFIED
                if provisional
                else OutcomeStatus.SATISFIED
            )
        elif indeterminate_count:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        required = len(child_outcomes)
    elif isinstance(node, AnyOfNode):
        if satisfied >= 1:
            status = (
                OutcomeStatus.PROVISIONALLY_SATISFIED
                if provisional
                and not any(c.status == OutcomeStatus.SATISFIED for c in child_outcomes)
                else OutcomeStatus.SATISFIED
            )
        elif indeterminate_count:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        required = 1
    elif isinstance(node, AtLeastNode):
        if satisfied >= node.count:
            status = (
                OutcomeStatus.PROVISIONALLY_SATISFIED
                if provisional
                else OutcomeStatus.SATISFIED
            )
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
        if satisfied == node.count and not indeterminate_count:
            status = (
                OutcomeStatus.PROVISIONALLY_SATISFIED
                if provisional
                else OutcomeStatus.SATISFIED
            )
        elif indeterminate_count:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        required = node.count
    else:
        return _leaf_outcome(node, graph, assignments)

    return RequirementOutcome(
        requirement_id=node.node_id,
        status=status,
        satisfied_amount=satisfied,
        required_amount=required,
        child_outcomes=child_outcomes,
        facts=(
            ExplanationFact(
                code="COMPOSITE",
                message=f"{satisfied} child requirement(s) are satisfied; {required} required.",
                entity_refs=(node.node_id,),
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
