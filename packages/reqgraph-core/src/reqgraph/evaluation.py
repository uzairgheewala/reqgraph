from __future__ import annotations

from typing import Literal

from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, FrozenModel, Severity
from reqgraph.compiler import CompilationArtifact, compile_program
from reqgraph.eligibility import EligibilityGraph, EligibilityState, build_eligibility_graph
from reqgraph.evidence import EvidencePolicySet, EvidenceSnapshot
from reqgraph.outcomes import (
    ExplanationFact,
    OutcomeStatus,
    RequirementOutcome,
    evaluate_requirement_outcome,
)
from reqgraph.requirements import (
    AnyOfNode,
    AtLeastNode,
    CreditMinimumNode,
    ExactlyNode,
    RequirementNode,
    RequirementProgramVersion,
)


class EvaluationResult(FrozenModel):
    schema_version: Literal["evaluation-result.v1"] = "evaluation-result.v1"
    status: OutcomeStatus
    compilation: CompilationArtifact
    eligibility_graph: EligibilityGraph | None = None
    root_outcome: RequirementOutcome | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str | None = None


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


def _conflict_requires_joint_allocation(
    node: RequirementNode,
    contested_requirements: set[str],
) -> bool:
    children = getattr(node, "children", None)
    if children is None:
        return False
    if any(
        _conflict_requires_joint_allocation(child, contested_requirements)
        for child in children
    ):
        return True
    if isinstance(node, AnyOfNode):
        return False
    relevant_children = sum(
        bool(_leaf_ids(child) & contested_requirements) for child in children
    )
    if node.kind == "all_of":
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
        return EvaluationResult(
            status=OutcomeStatus.INVALID_PROGRAM,
            compilation=compilation,
            diagnostics=compilation.diagnostics,
        )

    normalized = compilation.normalized_program
    effective_policies = policies or EvidencePolicySet()
    graph = build_eligibility_graph(normalized, snapshot, effective_policies)
    root = evaluate_requirement_outcome(normalized.root, graph)
    diagnostics = [*compilation.diagnostics, *graph.diagnostics]

    contested = _contention(graph, normalized.root)
    contested_requirements = {
        requirement
        for requirements in contested.values()
        for requirement in requirements
    }
    if contested and _conflict_requires_joint_allocation(
        normalized.root,
        contested_requirements,
    ):
        diagnostics.append(
            Diagnostic(
                code="EVAL-W001",
                severity=Severity.WARNING,
                message=(
                    "ALLOCATION_REQUIRED: contested evidence is eligible for multiple consuming "
                    "requirements; direct evaluation will not guess an allocation."
                ),
                entity_refs=tuple(sorted(contested)),
                details={"contested": contested},
            )
        )
        root = root.model_copy(
            update={
                "status": OutcomeStatus.INDETERMINATE,
                "facts": root.facts
                + (
                    ExplanationFact(
                        code="ALLOCATION_REQUIRED",
                        message=(
                            "A solver must choose among competing eligible assignments before "
                            "the audit can be certified."
                        ),
                        entity_refs=tuple(sorted(contested)),
                    ),
                ),
            }
        )

    result_data = {
        "program": compilation.semantic_fingerprint,
        "evidence": snapshot,
        "policies": effective_policies,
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


__all__ = [
    "EvaluationResult",
    "ExplanationFact",
    "OutcomeStatus",
    "RequirementOutcome",
    "evaluate_program",
]
