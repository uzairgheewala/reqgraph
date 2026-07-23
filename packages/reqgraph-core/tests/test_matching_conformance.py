from __future__ import annotations

from itertools import product

from reqgraph.allocation import ObjectiveProfile
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.solvers.service import solve_program


def _matching_world(evidence_count: int, requirement_count: int, edge_bits: tuple[int, ...]):
    pairs = [
        (evidence_index, requirement_index)
        for evidence_index in range(evidence_count)
        for requirement_index in range(requirement_count)
    ]
    tags_by_evidence = {index: [] for index in range(evidence_count)}
    for present, (evidence_index, requirement_index) in zip(edge_bits, pairs, strict=True):
        if present:
            tags_by_evidence[evidence_index].append(f"requirement-{requirement_index}")

    program = {
        "program_id": "conformance:matching",
        "version": "1",
        "title": "Bounded matching conformance",
        "courses": [
            {
                "course_id": f"DEMO:C:{index}",
                "units": 4,
                "tags": tags_by_evidence[index],
            }
            for index in range(evidence_count)
        ],
        "root": {
            "kind": "all_of",
            "node_id": "root",
            "children": [
                {
                    "kind": "course_selector",
                    "node_id": f"requirement-{index}",
                    "required_tags": [f"requirement-{index}"],
                }
                for index in range(requirement_count)
            ],
        },
    }
    evidence = EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:matching-conformance",
            "version": "1",
            "student_id": "student:matching-conformance",
            "items": [
                {
                    "evidence_id": f"attempt:{index}",
                    "course_id": f"DEMO:C:{index}",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                }
                for index in range(evidence_count)
            ],
        }
    )
    return program, evidence


def test_matching_agrees_with_exhaustive_over_bounded_bipartite_universe():
    checked = 0
    for evidence_count in range(1, 4):
        for requirement_count in range(1, 4):
            edge_count = evidence_count * requirement_count
            for edge_bits in product((0, 1), repeat=edge_count):
                if not any(edge_bits):
                    continue
                program, evidence = _matching_world(
                    evidence_count,
                    requirement_count,
                    edge_bits,
                )
                for preserve_flexible_evidence in (True, False):
                    objective = ObjectiveProfile(
                        preserve_flexible_evidence=preserve_flexible_evidence
                    )
                    exhaustive = solve_program(
                        program,
                        evidence,
                        backend="exhaustive",
                        objective=objective,
                    )
                    matching = solve_program(
                        program,
                        evidence,
                        backend="matching",
                        objective=objective,
                    )

                    exhaustive_solution = exhaustive.run.solution_set.primary
                    matching_solution = matching.run.solution_set.primary
                    assert matching_solution.objective == exhaustive_solution.objective
                    assert matching_solution.canonical_key == exhaustive_solution.canonical_key
                    assert matching.run.validation.valid
                    checked += 1

    assert checked == 1346
