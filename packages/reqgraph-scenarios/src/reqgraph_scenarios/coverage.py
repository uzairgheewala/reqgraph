from __future__ import annotations

from collections import Counter, defaultdict, deque
from itertools import combinations

from reqgraph.canonical import semantic_fingerprint
from reqgraph_scenarios.models import (
    CoverageGap,
    CoverageLedger,
    CoverageObservation,
    CoveragePlan,
    CoverageSignature,
    GeneratorSpec,
    ScenarioExecution,
    ScenarioFamily,
    ScenarioSpec,
    SemanticKernel,
)
from reqgraph_scenarios.registry import FAMILY_REGISTRY


def _eligible_pairs(kernel: SemanticKernel) -> set[tuple[str, str]]:
    return {
        (edge.evidence_id, edge.requirement_id)
        for edge in kernel.eligibility
        if edge.state == "eligible"
    }


def _components(kernel: SemanticKernel, pairs: set[tuple[str, str]]) -> list[tuple[set[str], set[str], int]]:
    neighbors: dict[str, set[str]] = defaultdict(set)
    for evidence_id, requirement_id in pairs:
        e = f"e:{evidence_id}"
        r = f"r:{requirement_id}"
        neighbors[e].add(r)
        neighbors[r].add(e)
    for item in kernel.requirements:
        neighbors.setdefault(f"r:{item.requirement_id}", set())
    for item in kernel.evidence:
        neighbors.setdefault(f"e:{item.evidence_id}", set())
    seen: set[str] = set()
    result: list[tuple[set[str], set[str], int]] = []
    for start in sorted(neighbors):
        if start in seen:
            continue
        queue = deque([start])
        seen.add(start)
        vertices: set[str] = set()
        while queue:
            vertex = queue.popleft()
            vertices.add(vertex)
            for neighbor in neighbors[vertex]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    queue.append(neighbor)
        requirements = {item[2:] for item in vertices if item.startswith("r:")}
        evidence = {item[2:] for item in vertices if item.startswith("e:")}
        edge_count = sum(1 for e, r in pairs if e in evidence and r in requirements)
        result.append((requirements, evidence, edge_count))
    return result


def maximum_matching_size(kernel: SemanticKernel) -> int:
    adjacency: dict[str, list[str]] = defaultdict(list)
    for evidence_id, requirement_id in _eligible_pairs(kernel):
        adjacency[requirement_id].append(evidence_id)
    slots: list[str] = []
    for requirement in kernel.requirements:
        slots.extend([requirement.requirement_id] * requirement.demand)
    matched_evidence: dict[str, int] = {}

    def augment(slot_index: int, seen: set[str]) -> bool:
        requirement_id = slots[slot_index]
        for evidence_id in sorted(adjacency[requirement_id]):
            if evidence_id in seen:
                continue
            seen.add(evidence_id)
            prior = matched_evidence.get(evidence_id)
            if prior is None or augment(prior, seen):
                matched_evidence[evidence_id] = slot_index
                return True
        return False

    matched = 0
    for slot_index in range(len(slots)):
        if augment(slot_index, set()):
            matched += 1
    return matched


def graph_motifs(kernel: SemanticKernel) -> frozenset[str]:
    pairs = _eligible_pairs(kernel)
    motifs: set[str] = set()
    req_degree = Counter(requirement_id for _, requirement_id in pairs)
    ev_degree = Counter(evidence_id for evidence_id, _ in pairs)
    if any(value > 1 for value in ev_degree.values()):
        motifs.add("fork")
    if any(value > 1 for value in req_degree.values()):
        motifs.add("join")
    if pairs and all(req_degree[requirement.requirement_id] == 1 for requirement in kernel.requirements):
        motifs.add("isolated_assignment")

    components = _components(kernel, pairs)
    active_components = [item for item in components if item[2] > 0]
    if len(active_components) > 1:
        motifs.add("disconnected")
    for requirements, evidence, edge_count in active_components:
        if requirements and evidence and edge_count == len(requirements) * len(evidence):
            motifs.add("complete_bipartite")
        if edge_count >= len(requirements) + len(evidence):
            motifs.add("cycle")
        degrees = sorted(req_degree[r] for r in requirements) + sorted(ev_degree[e] for e in evidence)
        if degrees and len(set(degrees)) == 1 and len(requirements) > 1 and len(evidence) > 1:
            motifs.add("symmetric")

    total_demand = sum(item.demand for item in kernel.requirements)
    matching_size = maximum_matching_size(kernel)
    if matching_size < total_demand:
        motifs.add("hall_deficiency")
    if (
        len(kernel.requirements) == 2
        and len(kernel.evidence) == 2
        and len(pairs) == 3
        and matching_size == total_demand == 2
    ):
        motifs.add("alternating_path")
    if any(edge.state == "unknown" for edge in kernel.eligibility):
        motifs.add("uncertain_edge")
    if any(edge.state == "ineligible" for edge in kernel.eligibility):
        motifs.add("explicit_rejection")
    return frozenset(motifs)


def _scale_bucket(kernel: SemanticKernel | None, scenario: ScenarioSpec) -> str:
    if kernel is None:
        node_count = sum(1 for _ in _walk(scenario.construction.world.program.root)) if scenario.construction.world else 0
        evidence_count = len(scenario.construction.world.evidence.items) if scenario.construction.world else 0
        edge_count = 0
    else:
        node_count = len(kernel.requirements)
        evidence_count = len(kernel.evidence)
        edge_count = len(kernel.eligibility)
    score = node_count + evidence_count + edge_count
    if score <= 10:
        return "micro"
    if score <= 30:
        return "small"
    if score <= 100:
        return "medium"
    if score <= 300:
        return "large"
    return "adversarial"


def _walk(node):
    yield node
    for child in getattr(node, "children", ()):
        yield from _walk(child)
    selector = getattr(node, "selector", None)
    if selector is not None:
        yield from _walk(selector)


def classify_scenario(scenario: ScenarioSpec) -> CoverageSignature:
    kernel = scenario.construction.kernel
    if kernel is not None:
        primitives = {"course_count", kernel.root_kind}
        topologies = {kernel.root_kind}
        dimensions = {item.consumption_dimension for item in kernel.requirements}
        evidence_families = {item.status.value for item in kernel.evidence}
        information_states = {
            edge.state for edge in kernel.eligibility if edge.state in {"unknown", "ineligible"}
        }
        motifs = graph_motifs(kernel)
        if "alternating_path" in motifs:
            objective_conditions = {"scarcity_sensitive", "unique_complete_matching"}
        elif "symmetric" in motifs or "complete_bipartite" in motifs:
            objective_conditions = {"multiple_equivalent_optima", "canonical_tie_break"}
        elif "hall_deficiency" in motifs:
            objective_conditions = {"best_partial"}
        else:
            objective_conditions = {"objective_insensitive"}
        policies = {"overlap"} if kernel.overlaps else set()
    else:
        assert scenario.construction.world is not None
        world = scenario.construction.world
        nodes = list(_walk(world.program.root))
        primitives = {getattr(node, "kind", type(node).__name__) for node in nodes}
        topologies = {getattr(world.program.root, "kind", "unknown")}
        dimensions = {getattr(node, "consumption_dimension", "unknown") for node in nodes}
        evidence_families = {item.status.value for item in world.evidence.items}
        information_states = {
            item.status.value for item in world.evidence.items if item.status.value in {"pending", "in_progress"}
        }
        motifs = frozenset()
        objective_conditions = {"explicit_world"}
        policies = {
            *("overlap" for _ in world.policies.overlap_rules),
            *("transfer_limit" for _ in world.policies.transfer_credit_limits),
            "repeat_policy",
            "grade_policy",
        }
    exceptions = set()
    temporal = set()
    expected_statuses = {status.value for status in scenario.expectations.allowed_root_statuses}
    solver_capabilities = {profile.backend.value for profile in scenario.execution_profiles}
    if scenario.construction.world is not None:
        world = scenario.construction.world
        exceptions = {item.operation.value for item in world.exceptions.exceptions}
        if world.context.as_of:
            temporal.add("as_of")
        if world.program.effective_interval.valid_from or world.program.effective_interval.valid_until:
            temporal.add("effective_interval")
    if kernel is not None and any(edge.state == "unknown" for edge in kernel.eligibility):
        information_states.add("unknown")
    return CoverageSignature(
        families=scenario.intent.families,
        requirement_primitives=frozenset(primitives),
        requirement_topologies=frozenset(topologies),
        evidence_families=frozenset(evidence_families),
        eligibility_motifs=motifs,
        consumption_dimensions=frozenset(dimensions),
        policy_families=frozenset(policies),
        exception_operations=frozenset(exceptions),
        objective_conditions=frozenset(objective_conditions),
        temporal_conditions=frozenset(temporal),
        information_states=frozenset(information_states),
        expected_statuses=frozenset(expected_statuses),
        solver_capabilities=frozenset(solver_capabilities),
        scale_bucket=_scale_bucket(kernel, scenario),
    )


def build_coverage_ledger(executions: tuple[ScenarioExecution, ...]) -> CoverageLedger:
    observations = tuple(
        CoverageObservation(
            scenario_id=item.scenario.scenario_id,
            execution_fingerprint=item.semantic_fingerprint,
            signature=item.coverage,
            passed=item.status.value == "passed",
        )
        for item in executions
    )
    family_counts = Counter(
        family.value for observation in observations for family in observation.signature.families
    )
    motif_counts = Counter(
        motif for observation in observations for motif in observation.signature.eligibility_motifs
    )
    primitive_counts = Counter(
        primitive
        for observation in observations
        for primitive in observation.signature.requirement_primitives
    )
    status_counts = Counter(
        status for observation in observations for status in observation.signature.expected_statuses
    )
    interaction_counts = Counter()
    for observation in observations:
        families = sorted(family.value for family in observation.signature.families)
        for size in (2, 3):
            for interaction in combinations(families, size):
                interaction_counts["×".join(interaction)] += 1
    payload = {
        "observations": observations,
        "families": dict(family_counts),
        "motifs": dict(motif_counts),
        "primitives": dict(primitive_counts),
        "interactions": dict(interaction_counts),
        "statuses": dict(status_counts),
    }
    return CoverageLedger(
        observations=observations,
        family_counts=dict(sorted(family_counts.items())),
        motif_counts=dict(sorted(motif_counts.items())),
        primitive_counts=dict(sorted(primitive_counts.items())),
        interaction_counts=dict(sorted(interaction_counts.items())),
        status_counts=dict(sorted(status_counts.items())),
        semantic_fingerprint=semantic_fingerprint(payload),
    )


def plan_coverage(ledger: CoverageLedger) -> CoveragePlan:
    covered = set(ledger.family_counts)
    all_families = {family.value for family in ScenarioFamily}
    gaps: list[CoverageGap] = []
    motif_generators = {
        "alternating_path": GeneratorSpec(motif="alternating_path", requirement_count=2, evidence_count=2),
        "hall_deficiency": GeneratorSpec(motif="hall_deficiency", requirement_count=3, evidence_count=2),
        "symmetric": GeneratorSpec(motif="symmetric", requirement_count=2, evidence_count=2),
        "disconnected": GeneratorSpec(motif="disconnected", requirement_count=4, evidence_count=4),
        "fork": GeneratorSpec(motif="fork", requirement_count=2, evidence_count=1),
        "join": GeneratorSpec(motif="join", requirement_count=1, evidence_count=2),
    }
    for family in ScenarioFamily:
        if family.value not in covered:
            definition = FAMILY_REGISTRY[family]
            gaps.append(
                CoverageGap(
                    axis="family",
                    value=family.value,
                    priority=10,
                    rationale=f"No scenario covers {definition.name}: {definition.central_question}",
                )
            )
    for motif, generator in motif_generators.items():
        if ledger.motif_counts.get(motif, 0) == 0:
            gaps.append(
                CoverageGap(
                    axis="eligibility_motif",
                    value=motif,
                    priority=8,
                    rationale=f"No observed scenario exercises the {motif} graph motif.",
                    suggested_generator=generator,
                )
            )
    for family, count in sorted(ledger.family_counts.items()):
        if count == 1:
            gaps.append(
                CoverageGap(
                    axis="family_depth",
                    value=family,
                    priority=4,
                    rationale="The family has only one representative and no interaction redundancy.",
                )
            )
    gaps.sort(key=lambda item: (-item.priority, item.axis, item.value))
    payload = {"gaps": gaps, "covered": sorted(covered), "missing": sorted(all_families - covered)}
    return CoveragePlan(
        gaps=tuple(gaps),
        covered_families=tuple(sorted(covered)),
        missing_families=tuple(sorted(all_families - covered)),
        semantic_fingerprint=semantic_fingerprint(payload),
    )
