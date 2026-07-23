from __future__ import annotations

from reqgraph.allocation import (
    AllocationTopology,
    Assignment,
    SolveLimits,
    SolveStatus,
    SolverBackendName,
    build_allocation_problem,
    validate_solution,
)
from reqgraph.compiler import compile_program
from reqgraph.eligibility import build_eligibility_graph
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.outcomes import OutcomeStatus
from reqgraph.solvers.service import compare_program, solve_program


def adversarial_program():
    return {
        "program_id": "demo:alternating-path",
        "version": "1",
        "title": "Alternating path",
        "courses": [
            {
                "course_id": "DEMO:CSE:151B",
                "units": 4,
                "tags": ["upper_division", "ml"],
            },
            {
                "course_id": "DEMO:PHIL:174",
                "units": 4,
                "tags": ["upper_division"],
            },
        ],
        "root": {
            "kind": "all_of",
            "node_id": "root",
            "children": [
                {
                    "kind": "course_selector",
                    "node_id": "broad",
                    "required_tags": ["upper_division"],
                },
                {
                    "kind": "course_selector",
                    "node_id": "narrow",
                    "required_tags": ["ml"],
                },
            ],
        },
    }


def adversarial_evidence():
    return EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:alternating-path",
            "version": "1",
            "student_id": "student:1",
            "items": [
                {
                    "evidence_id": "attempt:flexible",
                    "course_id": "DEMO:CSE:151B",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                },
                {
                    "evidence_id": "attempt:general",
                    "course_id": "DEMO:PHIL:174",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                },
            ],
        }
    )


def test_problem_classifies_matching_region():
    compiled = compile_program(adversarial_program())
    graph = build_eligibility_graph(compiled.normalized_program, adversarial_evidence())
    problem = build_allocation_problem(compiled.normalized_program, graph)
    assert problem.topology == AllocationTopology.BIPARTITE_MATCHING
    assert problem.estimated_state_count == 6
    assert problem.evidence_flexibility["canonical:DEMO:CSE:151B"] == 2


def test_greedy_fails_but_exact_backends_recover():
    greedy = solve_program(adversarial_program(), adversarial_evidence(), backend="greedy")
    exhaustive = solve_program(adversarial_program(), adversarial_evidence(), backend="exhaustive")
    matching = solve_program(adversarial_program(), adversarial_evidence(), backend="matching")

    assert greedy.status == OutcomeStatus.UNSATISFIED
    assert exhaustive.status == OutcomeStatus.SATISFIED
    assert matching.status == OutcomeStatus.SATISFIED
    assert exhaustive.run.validation.valid
    assert matching.run.validation.valid
    assert exhaustive.run.solution_set.primary.canonical_key == matching.run.solution_set.primary.canonical_key


def test_auto_selects_matching_for_supported_topology():
    result = solve_program(adversarial_program(), adversarial_evidence(), backend="auto")
    assert result.status == OutcomeStatus.SATISFIED
    assert result.run.backend_selected == SolverBackendName.MATCHING
    assert any(item.code == "SOL-I001" for item in result.run.diagnostics)


def test_comparison_reports_greedy_divergence():
    result = compare_program(
        adversarial_program(),
        adversarial_evidence(),
        backends=(
            SolverBackendName.GREEDY,
            SolverBackendName.EXHAUSTIVE,
            SolverBackendName.MATCHING,
        ),
    )
    codes = {item.code for item in result.comparison.divergences}
    assert "SOLVER_STATUS_DIVERGENCE" in codes
    assert result.comparison.consensus_status == OutcomeStatus.SATISFIED


def test_validator_rejects_duplicate_evidence_use():
    solved = solve_program(adversarial_program(), adversarial_evidence(), backend="matching")
    problem = solved.run.problem
    valid_solution = solved.run.solution_set.primary
    corrupted = valid_solution.model_copy(
        update={
            "assignments": (
                Assignment(
                    evidence_id="canonical:DEMO:CSE:151B",
                    requirement_id="broad",
                ),
                Assignment(
                    evidence_id="canonical:DEMO:CSE:151B",
                    requirement_id="narrow",
                ),
            )
        }
    )
    validation = validate_solution(problem, corrupted)
    assert not validation.valid
    assert any(item.code == "SOL-E004" for item in validation.diagnostics)


def test_exhaustive_limit_is_explicit():
    result = solve_program(
        adversarial_program(),
        adversarial_evidence(),
        backend="exhaustive",
        limits=SolveLimits(max_states=2, time_limit_seconds=10),
    )
    assert result.run.solution_set.solve_status == SolveStatus.LIMIT_REACHED
    assert any(item.code == "SOL-W001" for item in result.run.diagnostics)
