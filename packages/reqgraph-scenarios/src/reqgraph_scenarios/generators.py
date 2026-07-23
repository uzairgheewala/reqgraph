from __future__ import annotations

import random

from reqgraph.outcomes import OutcomeStatus
from reqgraph_scenarios.models import (
    ConstructionMode,
    ConstructionSpec,
    ExecutionProfile,
    ExpectationContract,
    GeneratorSpec,
    KernelEligibility,
    KernelEvidence,
    KernelRequirement,
    OracleKind,
    OracleSpec,
    ScenarioFamily,
    ScenarioIntent,
    ScenarioSpec,
    SemanticKernel,
)


def _motif_pairs(spec: GeneratorSpec) -> set[tuple[int, int]] | None:
    r = spec.requirement_count
    e = spec.evidence_count
    if spec.motif == "random":
        return None
    if spec.motif == "alternating_path":
        if r < 2 or e < 2:
            raise ValueError("alternating_path requires at least 2 requirements and 2 evidence items")
        return {(0, 0), (1, 0), (0, 1)}
    if spec.motif == "hall_deficiency":
        if r < 2 or e < 1:
            raise ValueError("hall_deficiency requires at least 2 requirements and 1 evidence item")
        return {(ri, 0) for ri in range(r)}
    if spec.motif == "symmetric":
        if r < 2 or e < 2:
            raise ValueError("symmetric requires at least 2 requirements and 2 evidence items")
        return {(ri, ei) for ri in range(r) for ei in range(e)}
    if spec.motif == "disconnected":
        if r < 2 or e < 2:
            raise ValueError("disconnected requires at least 2 requirements and 2 evidence items")
        split_r = max(1, r // 2)
        split_e = max(1, e // 2)
        return {
            *((ri, ei) for ri in range(split_r) for ei in range(split_e)),
            *((ri, ei) for ri in range(split_r, r) for ei in range(split_e, e)),
        }
    if spec.motif == "fork":
        if r < 2 or e < 1:
            raise ValueError("fork requires at least 2 requirements and 1 evidence item")
        return {(ri, 0) for ri in range(r)}
    if spec.motif == "join":
        if r < 1 or e < 2:
            raise ValueError("join requires at least 1 requirement and 2 evidence items")
        return {(0, ei) for ei in range(e)}
    raise ValueError(f"unsupported motif {spec.motif}")


def generate_scenario(spec: GeneratorSpec) -> ScenarioSpec:
    rng = random.Random(spec.seed)
    requirements = tuple(
        KernelRequirement(
            requirement_id=f"R{index + 1}",
            demand=rng.randint(spec.demand_min, spec.demand_max),
            label=f"Generated requirement {index + 1}",
        )
        for index in range(spec.requirement_count)
    )
    evidence = tuple(
        KernelEvidence(
            evidence_id=f"E{index + 1}",
            subject="GEN",
            number=str(100 + index),
            label=f"Generated evidence {index + 1}",
        )
        for index in range(spec.evidence_count)
    )
    pairs = _motif_pairs(spec)
    if pairs is None:
        pairs = {
            (ri, ei)
            for ri in range(spec.requirement_count)
            for ei in range(spec.evidence_count)
            if rng.random() <= spec.edge_probability
        }
        if spec.ensure_requirement_candidates and spec.evidence_count:
            for ri in range(spec.requirement_count):
                if not any(left == ri for left, _ in pairs):
                    pairs.add((ri, rng.randrange(spec.evidence_count)))
        if spec.ensure_evidence_candidates and spec.requirement_count:
            for ei in range(spec.evidence_count):
                if not any(right == ei for _, right in pairs):
                    pairs.add((rng.randrange(spec.requirement_count), ei))
    edges = tuple(
        KernelEligibility(evidence_id=f"E{ei + 1}", requirement_id=f"R{ri + 1}")
        for ri, ei in sorted(pairs)
    )
    kernel = SemanticKernel(
        kernel_id=f"generated:{spec.generator_id}:{spec.seed}:{spec.motif}",
        title=f"Generated {spec.motif} scenario",
        requirements=requirements,
        evidence=evidence,
        eligibility=edges,
    )
    expected = OutcomeStatus.SATISFIED
    if sum(item.demand for item in requirements) > len(evidence):
        expected = OutcomeStatus.UNSATISFIED
    families = {ScenarioFamily.ALLOCATION, ScenarioFamily.ELIGIBILITY}
    if spec.motif in {"symmetric", "alternating_path", "hall_deficiency"}:
        families.add(ScenarioFamily.OBJECTIVE)
    return ScenarioSpec(
        scenario_id=f"scenario:{kernel.kernel_id}",
        title=kernel.title,
        description="Constraint-aware generated semantic kernel.",
        intent=ScenarioIntent(
            families=frozenset(families),
            behaviors_under_test=frozenset({spec.motif}),
        ),
        construction=ConstructionSpec(
            mode=ConstructionMode.GENERATED,
            kernel=kernel,
            seed=spec.seed,
        ),
        execution_profiles=(
            ExecutionProfile(profile_id="greedy", backend="greedy"),
            ExecutionProfile(profile_id="exhaustive", backend="exhaustive"),
            ExecutionProfile(profile_id="matching", backend="matching"),
        ),
        oracle=OracleSpec(
            kinds=frozenset({OracleKind.EXPECTATION, OracleKind.EXHAUSTIVE, OracleKind.DIFFERENTIAL})
        ),
        expectations=ExpectationContract(
            allowed_root_statuses=frozenset({expected}),
            require_valid_solution=True,
        ),
        tags=frozenset({"generated", spec.motif}),
    )
