from __future__ import annotations

from collections import Counter
from itertools import permutations

from reqgraph.canonical import semantic_fingerprint
from reqgraph.outcomes import OutcomeStatus
from reqgraph_scenarios.coverage import graph_motifs, maximum_matching_size
from reqgraph_scenarios.generators import generate_scenario
from reqgraph_scenarios.models import (
    BoundedUniverseResult,
    BoundedUniverseSpec,
    ConstructionMode,
    ConstructionSpec,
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
    UniverseGraphRecord,
)


def _canonical_key(
    requirement_count: int,
    evidence_count: int,
    pairs: set[tuple[int, int]],
) -> str:
    best: str | None = None
    for req_perm in permutations(range(requirement_count)):
        req_position = {old: new for new, old in enumerate(req_perm)}
        for ev_perm in permutations(range(evidence_count)):
            ev_position = {old: new for new, old in enumerate(ev_perm)}
            bits = ["0"] * (requirement_count * evidence_count)
            for req_index, ev_index in pairs:
                mapped_req = req_position[req_index]
                mapped_ev = ev_position[ev_index]
                bits[mapped_req * evidence_count + mapped_ev] = "1"
            value = "".join(bits)
            if best is None or value < best:
                best = value
    return best or ""


def _scenario_from_pairs(
    spec: BoundedUniverseSpec,
    canonical_key: str,
    pairs: set[tuple[int, int]],
) -> ScenarioSpec:
    requirements = tuple(
        KernelRequirement(requirement_id=f"R{index + 1}", demand=1)
        for index in range(spec.requirement_count)
    )
    evidence = tuple(
        KernelEvidence(evidence_id=f"E{index + 1}", number=str(100 + index))
        for index in range(spec.evidence_count)
    )
    kernel = SemanticKernel(
        kernel_id=f"universe:{spec.requirement_count}x{spec.evidence_count}:{canonical_key or 'empty'}",
        title=f"Bounded graph {canonical_key or 'empty'}",
        requirements=requirements,
        evidence=evidence,
        eligibility=tuple(
            KernelEligibility(
                requirement_id=f"R{req_index + 1}",
                evidence_id=f"E{ev_index + 1}",
            )
            for req_index, ev_index in sorted(pairs)
        ),
    )
    feasible = maximum_matching_size(kernel) == spec.requirement_count
    return ScenarioSpec(
        scenario_id=f"scenario:{kernel.kernel_id}",
        title=kernel.title,
        intent=ScenarioIntent(
            families=frozenset({ScenarioFamily.ALLOCATION, ScenarioFamily.ELIGIBILITY}),
            behaviors_under_test=graph_motifs(kernel),
        ),
        construction=ConstructionSpec(mode=ConstructionMode.GENERATED, kernel=kernel),
        oracle=OracleSpec(kinds=frozenset({OracleKind.EXHAUSTIVE, OracleKind.DIFFERENTIAL})),
        expectations=ExpectationContract(
            allowed_root_statuses=frozenset(
                {OutcomeStatus.SATISFIED if feasible else OutcomeStatus.UNSATISFIED}
            )
        ),
        tags=frozenset({"bounded-universe", f"{spec.requirement_count}x{spec.evidence_count}"}),
    )


def enumerate_bounded_universe(spec: BoundedUniverseSpec) -> BoundedUniverseResult:
    edge_slots = spec.requirement_count * spec.evidence_count
    labeled_count = 1 << edge_slots
    if labeled_count > spec.max_labeled_graphs:
        raise ValueError(
            f"bounded universe contains {labeled_count} labeled graphs, exceeding "
            f"max_labeled_graphs={spec.max_labeled_graphs}"
        )
    seen: dict[str, tuple[set[tuple[int, int]], SemanticKernel]] = {}
    accepted_labeled = 0
    for mask in range(labeled_count):
        if mask == 0 and not spec.include_empty_graph:
            continue
        pairs = {
            (slot // spec.evidence_count, slot % spec.evidence_count)
            for slot in range(edge_slots)
            if mask & (1 << slot)
        }
        if spec.require_covered_requirements and any(
            not any(req_index == row for req_index, _ in pairs)
            for row in range(spec.requirement_count)
        ):
            continue
        if spec.require_covered_evidence and any(
            not any(ev_index == column for _, ev_index in pairs)
            for column in range(spec.evidence_count)
        ):
            continue
        accepted_labeled += 1
        key = _canonical_key(spec.requirement_count, spec.evidence_count, pairs)
        if key in seen:
            continue
        scenario = _scenario_from_pairs(spec, key, pairs)
        assert scenario.construction.kernel is not None
        seen[key] = (pairs, scenario.construction.kernel)

    records: list[UniverseGraphRecord] = []
    motif_counts: Counter[str] = Counter()
    feasible_count = 0
    for key, (pairs, kernel) in sorted(seen.items()):
        motifs = graph_motifs(kernel)
        motif_counts.update(motifs)
        feasible = maximum_matching_size(kernel) == sum(item.demand for item in kernel.requirements)
        feasible_count += int(feasible)
        scenario = _scenario_from_pairs(spec, key, pairs) if spec.materialize_scenarios else None
        records.append(
            UniverseGraphRecord(
                canonical_key=key,
                edge_count=len(pairs),
                motifs=motifs,
                feasible=feasible,
                optimal_status=(
                    OutcomeStatus.SATISFIED.value if feasible else OutcomeStatus.UNSATISFIED.value
                ),
                scenario=scenario,
            )
        )
    payload = {
        "spec": spec,
        "labeled": labeled_count,
        "accepted": accepted_labeled,
        "graphs": records,
        "motifs": dict(motif_counts),
    }
    return BoundedUniverseResult(
        spec=spec,
        labeled_graph_count=labeled_count,
        accepted_labeled_graph_count=accepted_labeled,
        non_isomorphic_graph_count=len(records),
        feasible_count=feasible_count,
        infeasible_count=len(records) - feasible_count,
        motif_counts=dict(sorted(motif_counts.items())),
        graphs=tuple(records),
        semantic_fingerprint=semantic_fingerprint(payload),
    )
