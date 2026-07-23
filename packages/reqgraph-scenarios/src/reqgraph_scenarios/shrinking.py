from __future__ import annotations

from reqgraph_scenarios.execution import execute_scenario
from reqgraph_scenarios.models import (
    ConstructionMode,
    ConstructionSpec,
    ScenarioRunStatus,
    ScenarioSpec,
    ShrinkRequest,
    ShrinkResult,
)


def _fails(execution, failure_kind: str) -> bool:
    if failure_kind == "differential":
        return bool(execution.oracle.differential_divergences)
    return execution.status == ScenarioRunStatus.FAILED


def _replace_kernel(scenario: ScenarioSpec, *, requirements=None, evidence=None, eligibility=None) -> ScenarioSpec:
    kernel = scenario.construction.kernel
    assert kernel is not None
    update = {}
    if requirements is not None:
        update["requirements"] = tuple(requirements)
    if evidence is not None:
        update["evidence"] = tuple(evidence)
    if eligibility is not None:
        update["eligibility"] = tuple(eligibility)
    new_kernel = kernel.model_copy(update=update)
    return scenario.model_copy(
        update={
            "construction": ConstructionSpec(
                mode=ConstructionMode.DERIVED,
                kernel=new_kernel,
                parent_scenario_ids=(scenario.scenario_id,),
                transformations=scenario.construction.transformations,
                seed=scenario.construction.seed,
            )
        }
    )


def shrink_scenario(request: ShrinkRequest) -> ShrinkResult:
    if request.scenario.construction.kernel is None:
        raise ValueError("Milestone D shrinker currently requires a semantic kernel")
    original = request.scenario
    current = original
    execution = execute_scenario(current)
    if not _fails(execution, request.failure_kind):
        return ShrinkResult(
            original=original,
            minimized=original,
            iterations=0,
            removed_requirements=0,
            removed_evidence=0,
            removed_edges=0,
            failure_preserved=False,
            execution=execution,
        )
    iterations = 0
    changed = True
    while changed and iterations < request.max_iterations:
        changed = False
        kernel = current.construction.kernel
        assert kernel is not None

        for edge_index in range(len(kernel.eligibility)):
            if iterations >= request.max_iterations:
                break
            iterations += 1
            candidate_edges = list(kernel.eligibility)
            candidate_edges.pop(edge_index)
            candidate = _replace_kernel(current, eligibility=candidate_edges)
            candidate_execution = execute_scenario(candidate)
            if _fails(candidate_execution, request.failure_kind):
                current = candidate
                execution = candidate_execution
                changed = True
                break
        if changed:
            continue

        kernel = current.construction.kernel
        assert kernel is not None
        for evidence_index in range(len(kernel.evidence)):
            if iterations >= request.max_iterations:
                break
            iterations += 1
            evidence_id = kernel.evidence[evidence_index].evidence_id
            candidate_evidence = list(kernel.evidence)
            candidate_evidence.pop(evidence_index)
            candidate_edges = [edge for edge in kernel.eligibility if edge.evidence_id != evidence_id]
            candidate = _replace_kernel(current, evidence=candidate_evidence, eligibility=candidate_edges)
            candidate_execution = execute_scenario(candidate)
            if _fails(candidate_execution, request.failure_kind):
                current = candidate
                execution = candidate_execution
                changed = True
                break
        if changed:
            continue

        kernel = current.construction.kernel
        assert kernel is not None
        if len(kernel.requirements) > 1:
            for requirement_index in range(len(kernel.requirements)):
                if iterations >= request.max_iterations:
                    break
                iterations += 1
                requirement_id = kernel.requirements[requirement_index].requirement_id
                candidate_requirements = list(kernel.requirements)
                candidate_requirements.pop(requirement_index)
                candidate_edges = [edge for edge in kernel.eligibility if edge.requirement_id != requirement_id]
                candidate = _replace_kernel(
                    current,
                    requirements=candidate_requirements,
                    eligibility=candidate_edges,
                )
                candidate_execution = execute_scenario(candidate)
                if _fails(candidate_execution, request.failure_kind):
                    current = candidate
                    execution = candidate_execution
                    changed = True
                    break

    original_kernel = original.construction.kernel
    minimized_kernel = current.construction.kernel
    assert original_kernel is not None and minimized_kernel is not None
    return ShrinkResult(
        original=original,
        minimized=current,
        iterations=iterations,
        removed_requirements=len(original_kernel.requirements) - len(minimized_kernel.requirements),
        removed_evidence=len(original_kernel.evidence) - len(minimized_kernel.evidence),
        removed_edges=len(original_kernel.eligibility) - len(minimized_kernel.eligibility),
        failure_preserved=_fails(execution, request.failure_kind),
        execution=execution,
    )
