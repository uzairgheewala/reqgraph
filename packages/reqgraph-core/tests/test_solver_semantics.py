from __future__ import annotations

from reqgraph.allocation import SolverBackendName
from reqgraph.evidence import EvidenceSnapshot, EvidencePolicySet, RepeatRule
from reqgraph.outcomes import OutcomeStatus
from reqgraph.solvers.cp_sat import CpSatBackend
from reqgraph.solvers.service import solve_program


def snapshot(*items):
    return EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:solver",
            "version": "1",
            "student_id": "student:solver",
            "items": list(items),
        }
    )


def test_exhaustive_handles_any_of_without_overassignment():
    program = {
        "program_id": "demo:any-solver",
        "version": "1",
        "title": "Any solver",
        "courses": [
            {"course_id": "DEMO:CSE:100", "units": 4, "tags": ["core"]},
        ],
        "root": {
            "kind": "any_of",
            "node_id": "root",
            "children": [
                {"kind": "exact_course", "node_id": "exact", "course_id": "DEMO:CSE:100"},
                {"kind": "course_selector", "node_id": "tagged", "required_tags": ["core"]},
            ],
        },
    }
    evidence = snapshot(
        {
            "evidence_id": "attempt:100",
            "course_id": "DEMO:CSE:100",
            "status": "completed",
            "grade": "A",
            "units_earned": 4,
        }
    )
    result = solve_program(program, evidence, backend="exhaustive")
    assert result.status == OutcomeStatus.SATISFIED
    assert len(result.run.solution_set.primary.assignments) == 1
    assert result.run.problem.topology.value == "general"


def test_course_count_respects_course_distinctness():
    program = {
        "program_id": "demo:count-solver",
        "version": "1",
        "title": "Count solver",
        "courses": [
            {"course_id": "DEMO:CSE:100", "units": 4, "tags": ["core"]},
        ],
        "root": {
            "kind": "course_count",
            "node_id": "two",
            "count": 2,
            "distinct_by": "course",
            "selector": {
                "kind": "course_selector",
                "node_id": "selector",
                "required_tags": ["core"],
            },
        },
    }
    evidence = snapshot(
        {
            "evidence_id": "attempt:1",
            "course_id": "DEMO:CSE:100",
            "status": "completed",
            "grade": "B",
            "units_earned": 4,
        },
        {
            "evidence_id": "attempt:2",
            "course_id": "DEMO:CSE:100",
            "status": "completed",
            "grade": "A",
            "units_earned": 4,
        },
    )
    result = solve_program(
        program,
        evidence,
        EvidencePolicySet(repeat_rule=RepeatRule.ALL_ATTEMPTS),
        backend="exhaustive",
    )
    assert result.status == OutcomeStatus.UNSATISFIED
    assert len(result.run.solution_set.primary.assignments) <= 1


def test_cp_sat_capability_is_explicit_when_dependency_missing_or_present(simple_program_data, simple_evidence_data):
    evidence = EvidenceSnapshot.model_validate(simple_evidence_data)
    solved = solve_program(simple_program_data, evidence, backend=SolverBackendName.CP_SAT)
    support = CpSatBackend().supports(solved.run.problem)
    if support.supported:
        assert solved.run.solution_set.primary is not None
        assert solved.run.validation.valid
    else:
        assert solved.run.solution_set.solve_status.value == "unsupported"
        assert "ortools" in support.reasons[0]


def test_zero_count_requirement_is_satisfied_without_assignments():
    program = {
        "program_id": "demo:zero-count-solver",
        "version": "1",
        "title": "Zero count",
        "courses": [{"course_id": "DEMO:CSE:100", "units": 4, "tags": ["core"]}],
        "root": {
            "kind": "course_count",
            "node_id": "zero",
            "count": 0,
            "selector": {
                "kind": "course_selector",
                "node_id": "selector",
                "required_tags": ["core"],
            },
        },
    }
    evidence = snapshot(
        {
            "evidence_id": "attempt:100",
            "course_id": "DEMO:CSE:100",
            "status": "completed",
            "grade": "A",
            "units_earned": 4,
        }
    )
    result = solve_program(program, evidence, backend="exhaustive")
    assert result.status == OutcomeStatus.SATISFIED
    assert result.run.solution_set.primary.assignments == ()


def test_exhaustive_retains_equivalent_optima_for_any_of():
    program = {
        "program_id": "demo:any-alternatives",
        "version": "1",
        "title": "Any alternatives",
        "courses": [{"course_id": "DEMO:CSE:100", "units": 4, "tags": ["core"]}],
        "root": {
            "kind": "any_of",
            "node_id": "root",
            "children": [
                {"kind": "exact_course", "node_id": "a", "course_id": "DEMO:CSE:100"},
                {"kind": "course_selector", "node_id": "b", "required_tags": ["core"]},
            ],
        },
    }
    evidence = snapshot(
        {
            "evidence_id": "attempt:100",
            "course_id": "DEMO:CSE:100",
            "status": "completed",
            "grade": "A",
            "units_earned": 4,
        }
    )
    result = solve_program(program, evidence, backend="exhaustive")
    solution_set = result.run.solution_set
    assert solution_set.primary.canonical_key == ("a<-canonical:DEMO:CSE:100",)
    assert len(solution_set.alternatives) == 1
    assert solution_set.alternatives[0].canonical_key == ("b<-canonical:DEMO:CSE:100",)


def test_exhaustive_prefers_completed_evidence_over_provisional():
    program = {
        "program_id": "demo:completed-preference",
        "version": "1",
        "title": "Completed preference",
        "courses": [{"course_id": "DEMO:CSE:100", "units": 4}],
        "root": {
            "kind": "exact_course",
            "node_id": "required",
            "course_id": "DEMO:CSE:100",
        },
    }
    evidence = snapshot(
        {
            "evidence_id": "attempt:completed",
            "course_id": "DEMO:CSE:100",
            "status": "completed",
            "grade": "B",
            "units_earned": 4,
        },
        {
            "evidence_id": "attempt:progress",
            "course_id": "DEMO:CSE:100",
            "status": "in_progress",
            "units_earned": 4,
        },
    )
    result = solve_program(
        program,
        evidence,
        EvidencePolicySet(repeat_rule=RepeatRule.ALL_ATTEMPTS),
        backend="exhaustive",
    )
    assert result.status == OutcomeStatus.SATISFIED
    assigned_id = result.run.solution_set.primary.assignments[0].evidence_id
    assigned = result.run.problem.evidence_map()[assigned_id]
    assert assigned.status.value == "completed"
    assert assigned.selected_attempt_ids == ("attempt:completed",)


def test_general_cardinality_composites_are_solved_by_exhaustive():
    program = {
        "program_id": "demo:cardinality-composites",
        "version": "1",
        "title": "Cardinality composites",
        "courses": [
            {"course_id": "DEMO:CSE:100", "units": 4},
            {"course_id": "DEMO:CSE:101", "units": 4},
            {"course_id": "DEMO:CSE:102", "units": 4},
        ],
        "root": {
            "kind": "all_of",
            "node_id": "root",
            "children": [
                {
                    "kind": "at_least",
                    "node_id": "at-least",
                    "count": 2,
                    "children": [
                        {"kind": "exact_course", "node_id": "c100", "course_id": "DEMO:CSE:100"},
                        {"kind": "exact_course", "node_id": "c101", "course_id": "DEMO:CSE:101"},
                        {"kind": "exact_course", "node_id": "c102", "course_id": "DEMO:CSE:102"},
                    ],
                },
                {
                    "kind": "at_most",
                    "node_id": "at-most",
                    "count": 1,
                    "children": [
                        {"kind": "exact_course", "node_id": "limit100", "course_id": "DEMO:CSE:100"},
                        {"kind": "exact_course", "node_id": "limit101", "course_id": "DEMO:CSE:101"},
                    ],
                },
            ],
        },
    }
    evidence = snapshot(
        {
            "evidence_id": "attempt:100",
            "course_id": "DEMO:CSE:100",
            "status": "completed",
            "grade": "A",
            "units_earned": 4,
        },
        {
            "evidence_id": "attempt:101",
            "course_id": "DEMO:CSE:101",
            "status": "completed",
            "grade": "A",
            "units_earned": 4,
        },
        {
            "evidence_id": "attempt:102",
            "course_id": "DEMO:CSE:102",
            "status": "completed",
            "grade": "A",
            "units_earned": 4,
        },
    )
    result = solve_program(program, evidence, backend="exhaustive")
    assert result.status == OutcomeStatus.SATISFIED
    assert result.run.validation.valid


def test_cp_sat_matches_exhaustive_on_alternating_path_when_available():
    import importlib.util

    import pytest

    if importlib.util.find_spec("ortools") is None:
        pytest.skip("OR-Tools is not installed in this environment.")

    program = {
        "program_id": "demo:cp-sat-alternating-path",
        "version": "1",
        "title": "CP-SAT alternating path parity",
        "courses": [
            {"course_id": "DEMO:CSE:151B", "units": 4, "tags": ["upper", "ml"]},
            {"course_id": "DEMO:PHIL:174", "units": 4, "tags": ["upper"]},
        ],
        "root": {
            "kind": "all_of",
            "node_id": "root",
            "children": [
                {
                    "kind": "course_selector",
                    "node_id": "broad",
                    "required_tags": ["upper"],
                },
                {
                    "kind": "course_selector",
                    "node_id": "narrow",
                    "required_tags": ["ml"],
                },
            ],
        },
    }
    evidence = snapshot(
        {
            "evidence_id": "attempt:flexible",
            "course_id": "DEMO:CSE:151B",
            "status": "completed",
            "grade": "A",
            "units_earned": 4,
        },
        {
            "evidence_id": "attempt:broad-only",
            "course_id": "DEMO:PHIL:174",
            "status": "completed",
            "grade": "A-",
            "units_earned": 4,
        },
    )

    exhaustive = solve_program(program, evidence, backend="exhaustive")
    cp_sat = solve_program(program, evidence, backend="cp_sat")

    assert cp_sat.status == exhaustive.status == OutcomeStatus.SATISFIED
    assert cp_sat.run.validation.valid
    assert cp_sat.run.solution_set.primary.objective == exhaustive.run.solution_set.primary.objective
    assert cp_sat.run.solution_set.primary.canonical_key == exhaustive.run.solution_set.primary.canonical_key


def test_cp_sat_matches_exhaustive_for_general_cardinality_when_available():
    import importlib.util

    import pytest

    if importlib.util.find_spec("ortools") is None:
        pytest.skip("OR-Tools is not installed in this environment.")

    program = {
        "program_id": "demo:cp-sat-cardinality",
        "version": "1",
        "title": "CP-SAT cardinality parity",
        "courses": [
            {"course_id": "DEMO:CSE:100", "units": 4},
            {"course_id": "DEMO:CSE:101", "units": 4},
            {"course_id": "DEMO:CSE:102", "units": 4},
        ],
        "root": {
            "kind": "at_least",
            "node_id": "root",
            "count": 2,
            "children": [
                {"kind": "exact_course", "node_id": "c100", "course_id": "DEMO:CSE:100"},
                {"kind": "exact_course", "node_id": "c101", "course_id": "DEMO:CSE:101"},
                {"kind": "exact_course", "node_id": "c102", "course_id": "DEMO:CSE:102"},
            ],
        },
    }
    evidence = snapshot(
        {
            "evidence_id": "attempt:100",
            "course_id": "DEMO:CSE:100",
            "status": "completed",
            "grade": "A",
            "units_earned": 4,
        },
        {
            "evidence_id": "attempt:101",
            "course_id": "DEMO:CSE:101",
            "status": "completed",
            "grade": "B",
            "units_earned": 4,
        },
    )

    exhaustive = solve_program(program, evidence, backend="exhaustive")
    cp_sat = solve_program(program, evidence, backend="cp_sat")

    assert cp_sat.status == exhaustive.status == OutcomeStatus.SATISFIED
    assert cp_sat.run.validation.valid
    assert cp_sat.run.solution_set.primary.objective == exhaustive.run.solution_set.primary.objective


def test_cp_sat_declines_unknown_eligibility_even_when_solver_is_installed():
    from reqgraph.allocation import build_allocation_problem
    from reqgraph.compiler import compile_program
    from reqgraph.eligibility import build_eligibility_graph

    program = {
        "program_id": "demo:cp-sat-unknown",
        "version": "1",
        "title": "Unknown eligibility",
        "courses": [{"course_id": "DEMO:CSE:100", "units": 4}],
        "root": {
            "kind": "exact_course",
            "node_id": "required",
            "course_id": "DEMO:CSE:100",
            "constraints": {"minimum_grade": "C"},
        },
    }
    evidence = snapshot(
        {
            "evidence_id": "attempt:pending-grade",
            "course_id": "DEMO:CSE:100",
            "status": "completed",
            "units_earned": 4,
        }
    )
    compilation = compile_program(program)
    graph = build_eligibility_graph(compilation.normalized_program, evidence)
    problem = build_allocation_problem(compilation.normalized_program, graph)

    support = CpSatBackend().supports(problem)
    assert not support.supported
    assert any("unknown eligibility" in reason.lower() for reason in support.reasons)


def test_cp_sat_canonical_tie_break_matches_exhaustive_when_available():
    import importlib.util

    import pytest

    if importlib.util.find_spec("ortools") is None:
        pytest.skip("OR-Tools is not installed in this environment.")

    program = {
        "program_id": "demo:cp-sat-canonical",
        "version": "1",
        "title": "CP-SAT canonical tie parity",
        "courses": [
            {
                "course_id": "DEMO:C:0",
                "units": 4,
                "tags": ["r0", "r1", "r2"],
            },
            {
                "course_id": "DEMO:C:1",
                "units": 4,
                "tags": ["r0", "r2"],
            },
        ],
        "root": {
            "kind": "all_of",
            "node_id": "root",
            "children": [
                {
                    "kind": "course_selector",
                    "node_id": f"r{index}",
                    "required_tags": [f"r{index}"],
                }
                for index in range(3)
            ],
        },
    }
    evidence = snapshot(
        {
            "evidence_id": "attempt:0",
            "course_id": "DEMO:C:0",
            "status": "completed",
            "grade": "A",
            "units_earned": 4,
        },
        {
            "evidence_id": "attempt:1",
            "course_id": "DEMO:C:1",
            "status": "completed",
            "grade": "A",
            "units_earned": 4,
        },
    )

    exhaustive = solve_program(program, evidence, backend="exhaustive")
    cp_sat = solve_program(program, evidence, backend="cp_sat")

    assert cp_sat.run.validation.valid
    assert cp_sat.run.solution_set.primary.objective == exhaustive.run.solution_set.primary.objective
    assert cp_sat.run.solution_set.primary.canonical_key == exhaustive.run.solution_set.primary.canonical_key


def test_matching_declines_unknown_eligibility_and_auto_preserves_indeterminate_status():
    program = {
        "program_id": "demo:matching-unknown",
        "version": "1",
        "title": "Matching unknown eligibility",
        "courses": [{"course_id": "DEMO:CSE:100", "units": 4}],
        "root": {
            "kind": "all_of",
            "node_id": "root",
            "children": [
                {
                    "kind": "exact_course",
                    "node_id": "required",
                    "course_id": "DEMO:CSE:100",
                    "constraints": {"minimum_grade": "C"},
                }
            ],
        },
    }
    evidence = snapshot(
        {
            "evidence_id": "attempt:pending-grade",
            "course_id": "DEMO:CSE:100",
            "status": "completed",
            "units_earned": 4,
        }
    )

    matching = solve_program(program, evidence, backend="matching")
    automatic = solve_program(program, evidence, backend="auto")

    assert matching.run.solution_set.solve_status.value == "unsupported"
    assert any(
        "unknown eligibility" in reason.lower()
        for reason in matching.run.solution_set.support.reasons
    )
    assert automatic.run.backend_selected == SolverBackendName.EXHAUSTIVE
    assert automatic.status == OutcomeStatus.INDETERMINATE
    assert automatic.run.validation.valid
