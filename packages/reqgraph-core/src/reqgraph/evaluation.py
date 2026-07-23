from __future__ import annotations

from typing import Literal

from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, FrozenModel, Severity
from reqgraph.compiler import CompilationArtifact, compile_program
from reqgraph.eligibility import EligibilityGraph, EligibilityState, build_eligibility_graph
from reqgraph.evidence import EvidencePolicySet, EvidenceSnapshot
from reqgraph.exceptions import ExceptionOverlayArtifact, ExceptionSetVersion, apply_exception_set
from reqgraph.outcomes import (
    ExplanationFact,
    OutcomeStatus,
    RequirementOutcome,
    evaluate_requirement_outcome,
)
from reqgraph.policies import PolicyResolution, PolicyStack, resolve_policy_stack
from reqgraph.requirements import (
    AnyOfNode,
    AtLeastNode,
    CreditMinimumNode,
    DistinctCountNode,
    ExactlyNode,
    GpaMinimumNode,
    RequirementNode,
    RequirementProgramVersion,
)
from reqgraph.temporal import TemporalContext, effective_interval_diagnostic


class EvaluationResult(FrozenModel):
    schema_version: Literal["evaluation-result.v1"] = "evaluation-result.v1"
    status: OutcomeStatus
    compilation: CompilationArtifact
    effective_compilation: CompilationArtifact | None = None
    policy_resolution: PolicyResolution | None = None
    exception_overlay: ExceptionOverlayArtifact | None = None
    eligibility_graph: EligibilityGraph | None = None
    root_outcome: RequirementOutcome | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str | None = None


def _exclusive_leaf_ids(node: RequirementNode) -> set[str]:
    if isinstance(node, (CreditMinimumNode, GpaMinimumNode, DistinctCountNode)):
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
    *,
    policy_stack: PolicyStack | None = None,
    exceptions: ExceptionSetVersion | None = None,
    context: TemporalContext | None = None,
) -> EvaluationResult:
    context = context or TemporalContext()
    compilation = compile_program(program)
    if compilation.normalized_program is None:
        return EvaluationResult(
            status=OutcomeStatus.INVALID_PROGRAM,
            compilation=compilation,
            diagnostics=compilation.diagnostics,
        )
    applicability = effective_interval_diagnostic(
        compilation.normalized_program.effective_interval,
        context,
        code="VER-E003",
        entity_type="Requirement program version",
        entity_id=f"{compilation.normalized_program.program_id}:{compilation.normalized_program.version}",
    )
    if applicability is not None:
        return EvaluationResult(
            status=OutcomeStatus.INVALID_PROGRAM,
            compilation=compilation,
            diagnostics=(*compilation.diagnostics, applicability),
        )

    policy_resolution = resolve_policy_stack(
        policy_stack,
        context,
        policies or EvidencePolicySet(),
    )
    overlay = apply_exception_set(
        compilation.normalized_program,
        snapshot,
        exceptions,
        context,
    )
    effective_compilation = compile_program(overlay.effective_program)
    if effective_compilation.normalized_program is None:
        diagnostics = (
            *compilation.diagnostics,
            *policy_resolution.diagnostics,
            *overlay.diagnostics,
            *effective_compilation.diagnostics,
        )
        return EvaluationResult(
            status=OutcomeStatus.INVALID_PROGRAM,
            compilation=compilation,
            effective_compilation=effective_compilation,
            policy_resolution=policy_resolution,
            exception_overlay=overlay,
            diagnostics=diagnostics,
        )

    normalized = effective_compilation.normalized_program
    graph = build_eligibility_graph(
        normalized,
        overlay.effective_evidence,
        policy_resolution.effective_policy,
        overlay,
        context,
    )
    root = evaluate_requirement_outcome(normalized.root, graph)
    diagnostics = [
        *compilation.diagnostics,
        *effective_compilation.diagnostics,
        *policy_resolution.diagnostics,
        *overlay.diagnostics,
        *graph.diagnostics,
    ]

    contested = _contention(graph, normalized.root)
    contested_requirements = {
        requirement
        for requirements in contested.values()
        for requirement in requirements
    }
    allocation_required = contested and _conflict_requires_joint_allocation(
        normalized.root,
        contested_requirements,
    )
    if graph.effective_policy.overlap_rules and contested:
        allocation_required = True
    if overlay.forced_assignments:
        allocation_required = True
    if allocation_required:
        diagnostics.append(
            Diagnostic(
                code="EVAL-W001",
                severity=Severity.WARNING,
                message=(
                    "ALLOCATION_REQUIRED: contested evidence or relational policy requires "
                    "joint allocation; direct evaluation will not guess a solution."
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
        "program": effective_compilation.semantic_fingerprint,
        "evidence": overlay.effective_evidence,
        "policies": policy_resolution.semantic_fingerprint,
        "exceptions": overlay.semantic_fingerprint,
        "context": context,
        "outcome": root,
    }
    return EvaluationResult(
        status=root.status,
        compilation=compilation,
        effective_compilation=effective_compilation,
        policy_resolution=policy_resolution,
        exception_overlay=overlay,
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
