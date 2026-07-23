from __future__ import annotations

from collections import defaultdict
from typing import Literal

from pydantic import Field

from reqgraph.common import FrozenModel
from reqgraph.eligibility import EligibilityGraph, EligibilityState
from reqgraph.evidence import AttemptStatus, CanonicalEvidence
from reqgraph.requirements import CreditMinimumNode, DistinctCountNode, GpaMinimumNode


class AggregateContribution(FrozenModel):
    evidence_id: str
    requirement_id: str
    kind: Literal["credits", "quality_points", "distinct_value"]
    raw_amount: float = 0
    recognized_amount: float = 0
    distinct_value: str | None = None
    completed: bool
    policy_refs: tuple[str, ...] = ()


class AggregateMeasurement(FrozenModel):
    requirement_id: str
    completed_amount: float
    total_amount: float
    required_amount: float
    unknown_evidence_ids: tuple[str, ...] = ()
    contributions: tuple[AggregateContribution, ...] = ()
    policy_refs: tuple[str, ...] = ()
    metadata: dict[str, str | float | int | bool | None] = Field(default_factory=dict)


def _edges(graph: EligibilityGraph, requirement_id: str):
    return [edge for edge in graph.edges if edge.requirement_id == requirement_id]


def _evidence(graph: EligibilityGraph) -> dict[str, CanonicalEvidence]:
    return {item.canonical_id: item for item in graph.evidence}


def _applicable_transfer_limits(node, graph: EligibilityGraph):
    return [
        rule
        for rule in graph.effective_policy.transfer_credit_limits
        if rule.effective_interval.contains(graph.temporal_context.as_of)
        and (rule.requirement_id is None or rule.requirement_id == node.node_id)
        and (rule.scope_id is None or rule.scope_id == node.scope_id)
    ]


def measure_credits(node: CreditMinimumNode, graph: EligibilityGraph) -> AggregateMeasurement:
    evidence_map = _evidence(graph)
    eligible_edges = sorted(
        (edge for edge in _edges(graph, node.node_id) if edge.state == EligibilityState.ELIGIBLE),
        key=lambda edge: edge.evidence_id,
    )
    unknown = tuple(
        sorted(
            edge.evidence_id
            for edge in _edges(graph, node.node_id)
            if edge.state == EligibilityState.UNKNOWN
        )
    )
    limits = _applicable_transfer_limits(node, graph)
    remaining_by_rule = {rule.rule_id: rule.max_credits for rule in limits}
    contributions: list[AggregateContribution] = []
    policy_refs: set[str] = set()

    for edge in eligible_edges:
        item = evidence_map[edge.evidence_id]
        raw = item.units_earned or 0
        recognized = raw
        refs: list[str] = []
        for rule in limits:
            if item.origin.value not in rule.source_origins:
                continue
            remaining = remaining_by_rule[rule.rule_id]
            allowed = min(recognized, remaining)
            remaining_by_rule[rule.rule_id] = max(0.0, remaining - allowed)
            recognized = allowed
            refs.append(rule.rule_id)
            policy_refs.add(rule.rule_id)
        contributions.append(
            AggregateContribution(
                evidence_id=item.canonical_id,
                requirement_id=node.node_id,
                kind="credits",
                raw_amount=raw,
                recognized_amount=recognized,
                completed=item.status == AttemptStatus.COMPLETED,
                policy_refs=tuple(refs),
            )
        )

    completed = sum(item.recognized_amount for item in contributions if item.completed)
    total = sum(item.recognized_amount for item in contributions)
    return AggregateMeasurement(
        requirement_id=node.node_id,
        completed_amount=completed,
        total_amount=total,
        required_amount=node.credits,
        unknown_evidence_ids=unknown,
        contributions=tuple(contributions),
        policy_refs=tuple(sorted(policy_refs)),
        metadata={
            "raw_total": sum(item.raw_amount for item in contributions),
            "credit_kind": node.credit_kind,
        },
    )


def measure_gpa(node: GpaMinimumNode, graph: EligibilityGraph) -> AggregateMeasurement:
    evidence_map = _evidence(graph)
    policy = graph.effective_policy.grade_policy
    contributions: list[AggregateContribution] = []
    unknown_ids: set[str] = {
        edge.evidence_id
        for edge in _edges(graph, node.node_id)
        if edge.state == EligibilityState.UNKNOWN
    }
    completed_quality = 0.0
    completed_credits = 0.0
    total_quality = 0.0
    total_credits = 0.0

    for edge in sorted(_edges(graph, node.node_id), key=lambda item: item.evidence_id):
        if edge.state != EligibilityState.ELIGIBLE:
            continue
        item = evidence_map[edge.evidence_id]
        grade_points = policy.score(item.grade)
        units = item.units_earned
        if grade_points is None or units is None or units <= 0:
            unknown_ids.add(item.canonical_id)
            continue
        quality = grade_points * units
        completed = item.status == AttemptStatus.COMPLETED
        total_quality += quality
        total_credits += units
        if completed:
            completed_quality += quality
            completed_credits += units
        contributions.append(
            AggregateContribution(
                evidence_id=item.canonical_id,
                requirement_id=node.node_id,
                kind="quality_points",
                raw_amount=quality,
                recognized_amount=quality,
                completed=completed,
                policy_refs=(policy.policy_id,),
            )
        )

    completed_gpa = completed_quality / completed_credits if completed_credits else 0.0
    total_gpa = total_quality / total_credits if total_credits else 0.0
    return AggregateMeasurement(
        requirement_id=node.node_id,
        completed_amount=completed_gpa,
        total_amount=total_gpa,
        required_amount=node.minimum_gpa,
        unknown_evidence_ids=tuple(sorted(unknown_ids)),
        contributions=tuple(contributions),
        policy_refs=(policy.policy_id,),
        metadata={
            "completed_graded_credits": completed_credits,
            "total_graded_credits": total_credits,
            "minimum_graded_credits": node.minimum_graded_credits,
        },
    )


def _distinct_value(node: DistinctCountNode, item: CanonicalEvidence, graph: EligibilityGraph) -> str:
    if node.distinct_by == "attempt":
        return item.canonical_id
    if node.distinct_by == "course":
        return item.course_id
    if node.distinct_by == "residency":
        return item.residency or "<unknown>"
    if node.distinct_by == "origin":
        return item.origin.value
    course = graph.program.course_map().get(item.course_id)
    if course is not None and course.subject is not None:
        return course.subject
    return item.course_id.split(":")[-2] if ":" in item.course_id else item.course_id


def measure_distinct(node: DistinctCountNode, graph: EligibilityGraph) -> AggregateMeasurement:
    evidence_map = _evidence(graph)
    completed_values: set[str] = set()
    total_values: set[str] = set()
    unknown_ids: set[str] = set()
    first_by_value: dict[str, AggregateContribution] = {}

    for edge in sorted(_edges(graph, node.node_id), key=lambda item: item.evidence_id):
        if edge.state == EligibilityState.UNKNOWN:
            unknown_ids.add(edge.evidence_id)
            continue
        if edge.state != EligibilityState.ELIGIBLE:
            continue
        item = evidence_map[edge.evidence_id]
        value = _distinct_value(node, item, graph)
        if value == "<unknown>":
            unknown_ids.add(item.canonical_id)
            continue
        total_values.add(value)
        completed = item.status == AttemptStatus.COMPLETED
        if completed:
            completed_values.add(value)
        first_by_value.setdefault(
            value,
            AggregateContribution(
                evidence_id=item.canonical_id,
                requirement_id=node.node_id,
                kind="distinct_value",
                raw_amount=1,
                recognized_amount=1,
                distinct_value=value,
                completed=completed,
            ),
        )

    return AggregateMeasurement(
        requirement_id=node.node_id,
        completed_amount=float(len(completed_values)),
        total_amount=float(len(total_values)),
        required_amount=float(node.count),
        unknown_evidence_ids=tuple(sorted(unknown_ids)),
        contributions=tuple(first_by_value[key] for key in sorted(first_by_value)),
        metadata={"distinct_by": node.distinct_by},
    )


def measure_aggregate(node, graph: EligibilityGraph) -> AggregateMeasurement:
    if isinstance(node, CreditMinimumNode):
        return measure_credits(node, graph)
    if isinstance(node, GpaMinimumNode):
        return measure_gpa(node, graph)
    if isinstance(node, DistinctCountNode):
        return measure_distinct(node, graph)
    raise TypeError(f"Unsupported aggregate node: {type(node).__name__}")
