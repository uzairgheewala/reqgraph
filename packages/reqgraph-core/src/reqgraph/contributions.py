from __future__ import annotations

from enum import StrEnum
from typing import Literal

from reqgraph.aggregates import AggregateContribution, AggregateMeasurement, measure_aggregate
from reqgraph.allocation import AllocationProblem, AllocationSolution, OverlapObservation, overlap_observations
from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import FrozenModel
from reqgraph.requirements import CreditMinimumNode, DistinctCountNode, GpaMinimumNode, RequirementNode


class ContributionKind(StrEnum):
    EXCLUSIVE_ASSIGNMENT = "exclusive_assignment"
    CREDIT = "credit"
    GPA = "gpa"
    DISTINCT = "distinct"


class ConsumptionRecord(FrozenModel):
    evidence_id: str
    requirement_id: str
    scope_id: str
    consumption_dimension: str
    kind: ContributionKind = ContributionKind.EXCLUSIVE_ASSIGNMENT
    exception_refs: tuple[str, ...] = ()


class AggregateRecord(FrozenModel):
    requirement_id: str
    kind: ContributionKind
    measurement: AggregateMeasurement


class ContributionLedger(FrozenModel):
    schema_version: Literal["contribution-ledger.v1"] = "contribution-ledger.v1"
    consumptions: tuple[ConsumptionRecord, ...]
    aggregates: tuple[AggregateRecord, ...]
    overlap_observations: tuple[OverlapObservation, ...]
    semantic_fingerprint: str


def _walk(node: RequirementNode):
    yield node
    for child in getattr(node, "children", ()):
        yield from _walk(child)


def build_contribution_ledger(
    problem: AllocationProblem,
    solution: AllocationSolution,
) -> ContributionLedger:
    demand_map = problem.demand_map()
    edge_map = {
        (edge.evidence_id, edge.requirement_id): edge
        for edge in problem.eligibility_graph.edges
    }
    consumptions = tuple(
        ConsumptionRecord(
            evidence_id=assignment.evidence_id,
            requirement_id=assignment.requirement_id,
            scope_id=demand_map[assignment.requirement_id].scope_id,
            consumption_dimension=demand_map[assignment.requirement_id].consumption_dimension,
            exception_refs=edge_map.get(assignment.key).exception_refs
            if edge_map.get(assignment.key) is not None
            else (),
        )
        for assignment in solution.assignments
    )
    aggregates: list[AggregateRecord] = []
    for node in _walk(problem.program.root):
        if isinstance(node, CreditMinimumNode):
            kind = ContributionKind.CREDIT
        elif isinstance(node, GpaMinimumNode):
            kind = ContributionKind.GPA
        elif isinstance(node, DistinctCountNode):
            kind = ContributionKind.DISTINCT
        else:
            continue
        aggregates.append(
            AggregateRecord(
                requirement_id=node.node_id,
                kind=kind,
                measurement=measure_aggregate(node, problem.eligibility_graph),
            )
        )
    overlaps = overlap_observations(problem, solution.assignments)
    payload = {
        "consumptions": consumptions,
        "aggregates": aggregates,
        "overlaps": overlaps,
    }
    return ContributionLedger(
        consumptions=consumptions,
        aggregates=tuple(aggregates),
        overlap_observations=overlaps,
        semantic_fingerprint=semantic_fingerprint(payload),
    )


__all__ = [
    "AggregateContribution",
    "AggregateRecord",
    "ConsumptionRecord",
    "ContributionKind",
    "ContributionLedger",
    "build_contribution_ledger",
]
