from __future__ import annotations

from reqgraph_scenarios.models import (
    ConstructionMode,
    ConstructionSpec,
    KernelEligibility,
    KernelEvidence,
    ScenarioSpec,
    TransformationKind,
    TransformationSpec,
)


def _next_id(prefix: str, existing: set[str]) -> str:
    index = 1
    while f"{prefix}{index}" in existing:
        index += 1
    return f"{prefix}{index}"


def transform_scenario(scenario: ScenarioSpec, transformation: TransformationSpec) -> ScenarioSpec:
    kernel = scenario.construction.kernel
    if kernel is None:
        raise ValueError("Milestone D structured transformations currently require a semantic kernel")
    requirements = list(kernel.requirements)
    evidence = list(kernel.evidence)
    edges = list(kernel.eligibility)
    parameters = transformation.parameters

    if transformation.kind == TransformationKind.REORDER:
        requirements.reverse()
        evidence.reverse()
        edges.reverse()
    elif transformation.kind == TransformationKind.RENAME:
        req_map = {item.requirement_id: f"R{index + 1}" for index, item in enumerate(requirements)}
        ev_map = {item.evidence_id: f"E{index + 1}" for index, item in enumerate(evidence)}
        requirements = [item.model_copy(update={"requirement_id": req_map[item.requirement_id]}) for item in requirements]
        evidence = [item.model_copy(update={"evidence_id": ev_map[item.evidence_id]}) for item in evidence]
        edges = [
            item.model_copy(
                update={
                    "requirement_id": req_map[item.requirement_id],
                    "evidence_id": ev_map[item.evidence_id],
                }
            )
            for item in edges
        ]
    elif transformation.kind == TransformationKind.ADD_IRRELEVANT_EVIDENCE:
        evidence_id = str(parameters.get("evidence_id") or _next_id("E", {item.evidence_id for item in evidence}))
        evidence.append(KernelEvidence(evidence_id=evidence_id, subject="IRR", number="999"))
    elif transformation.kind == TransformationKind.ADD_ELIGIBLE_EVIDENCE:
        evidence_id = str(parameters.get("evidence_id") or _next_id("E", {item.evidence_id for item in evidence}))
        target = str(parameters.get("requirement_id") or requirements[0].requirement_id)
        evidence.append(KernelEvidence(evidence_id=evidence_id, subject="ADD", number="100"))
        edges.append(KernelEligibility(evidence_id=evidence_id, requirement_id=target))
    elif transformation.kind == TransformationKind.REMOVE_EVIDENCE:
        evidence_id = str(parameters.get("evidence_id") or evidence[-1].evidence_id)
        evidence = [item for item in evidence if item.evidence_id != evidence_id]
        edges = [item for item in edges if item.evidence_id != evidence_id]
    elif transformation.kind == TransformationKind.REMOVE_ELIGIBILITY_EDGE:
        evidence_id = str(parameters.get("evidence_id") or edges[-1].evidence_id)
        requirement_id = str(parameters.get("requirement_id") or edges[-1].requirement_id)
        removed = False
        filtered = []
        for item in edges:
            if not removed and item.evidence_id == evidence_id and item.requirement_id == requirement_id:
                removed = True
                continue
            filtered.append(item)
        edges = filtered
    elif transformation.kind == TransformationKind.CLONE_EQUIVALENT_EVIDENCE:
        source_id = str(parameters.get("source_evidence_id") or evidence[0].evidence_id)
        source = next(item for item in evidence if item.evidence_id == source_id)
        clone_id = str(parameters.get("clone_id") or _next_id("E", {item.evidence_id for item in evidence}))
        evidence.append(source.model_copy(update={"evidence_id": clone_id, "course_id": None}))
        edges.extend(
            item.model_copy(update={"evidence_id": clone_id})
            for item in tuple(edges)
            if item.evidence_id == source_id
        )
    elif transformation.kind == TransformationKind.SCALE_DISCONNECTED:
        copies = int(parameters.get("copies") or 1)
        base_requirements = tuple(requirements)
        base_evidence = tuple(evidence)
        base_edges = tuple(edges)
        for copy_index in range(1, copies + 1):
            req_map = {item.requirement_id: f"{item.requirement_id}:copy{copy_index}" for item in base_requirements}
            ev_map = {item.evidence_id: f"{item.evidence_id}:copy{copy_index}" for item in base_evidence}
            requirements.extend(
                item.model_copy(update={"requirement_id": req_map[item.requirement_id]})
                for item in base_requirements
            )
            evidence.extend(
                item.model_copy(update={"evidence_id": ev_map[item.evidence_id], "course_id": None})
                for item in base_evidence
            )
            edges.extend(
                item.model_copy(
                    update={
                        "requirement_id": req_map[item.requirement_id],
                        "evidence_id": ev_map[item.evidence_id],
                    }
                )
                for item in base_edges
            )
    else:
        raise ValueError(f"unsupported transformation {transformation.kind.value}")

    transformed_kernel = kernel.model_copy(
        update={
            "kernel_id": f"{kernel.kernel_id}:{transformation.kind.value}",
            "title": f"{kernel.title} — {transformation.kind.value}",
            "requirements": tuple(requirements),
            "evidence": tuple(evidence),
            "eligibility": tuple(edges),
        }
    )
    return scenario.model_copy(
        update={
            "scenario_id": f"{scenario.scenario_id}:{transformation.kind.value}",
            "title": transformed_kernel.title,
            "construction": ConstructionSpec(
                mode=ConstructionMode.DERIVED,
                kernel=transformed_kernel,
                parent_scenario_ids=(scenario.scenario_id,),
                transformations=(*scenario.construction.transformations, transformation),
                seed=scenario.construction.seed,
            ),
            "tags": frozenset({*scenario.tags, "derived", transformation.kind.value}),
        }
    )
