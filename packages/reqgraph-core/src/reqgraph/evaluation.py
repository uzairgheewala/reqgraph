from __future__ import annotations

from enum import StrEnum
from typing import Literal

from reqgraph.canonical import semantic_fingerprint
from pydantic import Field

from reqgraph.common import Diagnostic, FrozenModel, Severity
from reqgraph.compiler import CompilationArtifact, compile_program
from reqgraph.eligibility import EligibilityGraph, EligibilityState, build_eligibility_graph
from reqgraph.evidence import EvidencePolicySet, EvidenceSnapshot
from reqgraph.requirements import (
    AllOfNode,
    AnyOfNode,
    AtLeastNode,
    AtMostNode,
    CourseCountNode,
    CreditMinimumNode,
    ExactlyNode,
    RequirementNode,
    RequirementProgramVersion,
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
    details: dict[str, str | float | int | None] = Field(default_factory=dict)


class RequirementOutcome(FrozenModel):
    requirement_id: str
    status: OutcomeStatus
    satisfied_amount: float | None = None
    required_amount: float | None = None
    contributing_evidence: tuple[str, ...] = ()
    facts: tuple[ExplanationFact, ...] = ()
    child_outcomes: tuple["RequirementOutcome", ...] = ()


class EvaluationResult(FrozenModel):
    schema_version: Literal["evaluation-result.v1"] = "evaluation-result.v1"
    status: OutcomeStatus
    compilation: CompilationArtifact
    eligibility_graph: EligibilityGraph | None = None
    root_outcome: RequirementOutcome | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str | None = None


def _edge_map(graph: EligibilityGraph):
    result: dict[str, list] = {}
    for edge in graph.edges:
        result.setdefault(edge.requirement_id, []).append(edge)
    return result


def _leaf_outcome(node: RequirementNode, graph: EligibilityGraph) -> RequirementOutcome:
    edges = _edge_map(graph).get(node.node_id, [])
    eligible = [edge for edge in edges if edge.state == EligibilityState.ELIGIBLE]
    unknown = [edge for edge in edges if edge.state == EligibilityState.UNKNOWN]

    if isinstance(node, CourseCountNode):
        evidence_by_id = {item.canonical_id: item for item in graph.evidence}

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
        return RequirementOutcome(
            requirement_id=node.node_id,
            status=status,
            satisfied_amount=amount,
            required_amount=node.count,
            contributing_evidence=tuple(edge.evidence_id for edge in eligible),
            facts=(ExplanationFact(code="COUNT", message=f"{amount} eligible distinct {node.distinct_by} value(s) found; {node.count} required.", entity_refs=(node.node_id,)),),
        )

    if isinstance(node, CreditMinimumNode):
        evidence_by_id = {item.canonical_id: item for item in graph.evidence}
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
            contributing_evidence=tuple(edge.evidence_id for edge in eligible),
            facts=(ExplanationFact(code="CREDITS", message=f"{credits:g} eligible credit(s) found ({completed_credits:g} completed); {node.credits:g} required.", entity_refs=(node.node_id,)),),
        )

    if eligible:
        provisional_ids = {
            item.canonical_id
            for item in graph.evidence
            if item.status.value in {"in_progress", "pending"}
        }
        provisional = all(edge.evidence_id in provisional_ids for edge in eligible)
        return RequirementOutcome(
            requirement_id=node.node_id,
            status=OutcomeStatus.PROVISIONALLY_SATISFIED if provisional else OutcomeStatus.SATISFIED,
            satisfied_amount=1,
            required_amount=1,
            contributing_evidence=tuple(edge.evidence_id for edge in eligible),
            facts=(ExplanationFact(code="ELIGIBLE_EVIDENCE", message="At least one eligible evidence item was found.", entity_refs=tuple(edge.evidence_id for edge in eligible)),),
        )
    if unknown:
        return RequirementOutcome(
            requirement_id=node.node_id,
            status=OutcomeStatus.INDETERMINATE,
            satisfied_amount=0,
            required_amount=1,
            facts=(ExplanationFact(code="UNKNOWN_ELIGIBILITY", message="Potential evidence exists, but eligibility cannot be established.", entity_refs=tuple(edge.evidence_id for edge in unknown)),),
        )
    return RequirementOutcome(
        requirement_id=node.node_id,
        status=OutcomeStatus.UNSATISFIED,
        satisfied_amount=0,
        required_amount=1,
        facts=(ExplanationFact(code="NO_ELIGIBLE_EVIDENCE", message="No eligible evidence item was found.", entity_refs=(node.node_id,)),),
    )


def _combine(node: RequirementNode, graph: EligibilityGraph) -> RequirementOutcome:
    children = getattr(node, "children", None)
    if children is None:
        return _leaf_outcome(node, graph)

    child_outcomes = tuple(_combine(child, graph) for child in children)
    satisfied = sum(child.status in {OutcomeStatus.SATISFIED, OutcomeStatus.PROVISIONALLY_SATISFIED} for child in child_outcomes)
    indeterminate = any(child.status == OutcomeStatus.INDETERMINATE for child in child_outcomes)
    provisional = any(child.status == OutcomeStatus.PROVISIONALLY_SATISFIED for child in child_outcomes)

    if isinstance(node, AllOfNode):
        if satisfied == len(child_outcomes):
            status = OutcomeStatus.PROVISIONALLY_SATISFIED if provisional else OutcomeStatus.SATISFIED
        elif indeterminate:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        required = len(child_outcomes)
    elif isinstance(node, AnyOfNode):
        if satisfied >= 1:
            status = OutcomeStatus.PROVISIONALLY_SATISFIED if provisional and not any(c.status == OutcomeStatus.SATISFIED for c in child_outcomes) else OutcomeStatus.SATISFIED
        elif indeterminate:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        required = 1
    elif isinstance(node, AtLeastNode):
        if satisfied >= node.count:
            status = OutcomeStatus.PROVISIONALLY_SATISFIED if provisional else OutcomeStatus.SATISFIED
        elif satisfied + sum(c.status == OutcomeStatus.INDETERMINATE for c in child_outcomes) >= node.count:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        required = node.count
    elif isinstance(node, AtMostNode):
        possible = satisfied + sum(c.status == OutcomeStatus.INDETERMINATE for c in child_outcomes)
        if satisfied > node.count:
            status = OutcomeStatus.UNSATISFIED
        elif possible > node.count:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.SATISFIED
        required = node.count
    elif isinstance(node, ExactlyNode):
        if satisfied == node.count and not indeterminate:
            status = OutcomeStatus.PROVISIONALLY_SATISFIED if provisional else OutcomeStatus.SATISFIED
        elif indeterminate:
            status = OutcomeStatus.INDETERMINATE
        else:
            status = OutcomeStatus.UNSATISFIED
        required = node.count
    else:
        return _leaf_outcome(node, graph)

    return RequirementOutcome(
        requirement_id=node.node_id,
        status=status,
        satisfied_amount=satisfied,
        required_amount=required,
        child_outcomes=child_outcomes,
        facts=(ExplanationFact(code="COMPOSITE", message=f"{satisfied} child requirement(s) are satisfied; {required} required.", entity_refs=(node.node_id,)),),
    )


def _exclusive_leaf_ids(node: RequirementNode) -> set[str]:
    if isinstance(node, CreditMinimumNode):
        return set()
    if getattr(node, "children", None) is None:
        return {node.node_id}
    result: set[str] = set()
    for child in node.children:
        result.update(_exclusive_leaf_ids(child))
    return result


def _leaf_ids(node: RequirementNode) -> set[str]:
    if getattr(node, "children", None) is None:
        return {node.node_id}
    result: set[str] = set()
    for child in node.children:
        result.update(_leaf_ids(child))
    return result


def _contention(graph: EligibilityGraph, root: RequirementNode) -> dict[str, list[str]]:
    exclusive_ids = _exclusive_leaf_ids(root)
    by_evidence: dict[str, list[str]] = {}
    for edge in graph.edges:
        if edge.state == EligibilityState.ELIGIBLE and edge.requirement_id in exclusive_ids:
            by_evidence.setdefault(edge.evidence_id, []).append(edge.requirement_id)
    return {
        evidence_id: sorted(set(requirements))
        for evidence_id, requirements in by_evidence.items()
        if len(set(requirements)) > 1
    }


def _conflict_requires_joint_allocation(node: RequirementNode, contested_requirements: set[str]) -> bool:
    children = getattr(node, "children", None)
    if children is None:
        return False
    if any(_conflict_requires_joint_allocation(child, contested_requirements) for child in children):
        return True
    if isinstance(node, AnyOfNode):
        return False
    relevant_children = sum(bool(_leaf_ids(child) & contested_requirements) for child in children)
    if isinstance(node, AllOfNode):
        return relevant_children >= 2
    if isinstance(node, AtLeastNode):
        return node.count > 1 and relevant_children >= 2
    if isinstance(node, ExactlyNode):
        return node.count > 1 and relevant_children >= 2
    return False


def evaluate_program(
    program: RequirementProgramVersion | dict,
    snapshot: EvidenceSnapshot,
    policies: EvidencePolicySet | None = None,
) -> EvaluationResult:
    compilation = compile_program(program)
    if compilation.normalized_program is None:
        return EvaluationResult(status=OutcomeStatus.INVALID_PROGRAM, compilation=compilation, diagnostics=compilation.diagnostics)

    normalized = compilation.normalized_program
    graph = build_eligibility_graph(normalized, snapshot, policies)
    root = _combine(normalized.root, graph)
    diagnostics = [*compilation.diagnostics, *graph.diagnostics]

    contested = _contention(graph, normalized.root)
    contested_requirements = {req for requirements in contested.values() for req in requirements}
    if contested and _conflict_requires_joint_allocation(normalized.root, contested_requirements):
        diagnostics.append(
            Diagnostic(
                code="EVAL-W001",
                severity=Severity.WARNING,
                message="ALLOCATION_REQUIRED: contested evidence is eligible for multiple consuming requirements; Milestone A will not guess an allocation.",
                entity_refs=tuple(sorted(contested)),
                details={"contested": contested},
            )
        )
        root = root.model_copy(
            update={
                "status": OutcomeStatus.INDETERMINATE,
                "facts": root.facts + (
                    ExplanationFact(
                        code="ALLOCATION_REQUIRED",
                        message="A solver must choose among competing eligible assignments before the audit can be certified.",
                        entity_refs=tuple(sorted(contested)),
                    ),
                ),
            }
        )

    result_data = {
        "program": compilation.semantic_fingerprint,
        "evidence": snapshot,
        "policies": policies or EvidencePolicySet(),
        "outcome": root,
    }
    return EvaluationResult(
        status=root.status,
        compilation=compilation,
        eligibility_graph=graph,
        root_outcome=root,
        diagnostics=tuple(diagnostics),
        semantic_fingerprint=semantic_fingerprint(result_data),
    )
