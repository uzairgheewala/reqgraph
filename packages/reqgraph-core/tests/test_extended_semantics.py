from reqgraph.compiler import compile_program, parse_document
from reqgraph.evaluation import OutcomeStatus, evaluate_program
from reqgraph.evidence import EvidenceSnapshot


def snapshot(*items):
    return EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:extended",
            "version": "1",
            "student_id": "student:extended",
            "items": list(items),
        }
    )


def course(evidence_id, course_id, *, status="completed", grade="A", units=4):
    return {
        "evidence_id": evidence_id,
        "course_id": course_id,
        "status": status,
        "grade": grade,
        "units_earned": units,
    }


def test_course_group_and_count():
    program = {
        "program_id": "demo:group-count",
        "version": "1",
        "title": "Group count",
        "courses": [
            {"course_id": "DEMO:CSE:101", "units": 4},
            {"course_id": "DEMO:CSE:102", "units": 4},
            {"course_id": "DEMO:CSE:103", "units": 4},
        ],
        "groups": [{"group_id": "core", "course_ids": ["DEMO:CSE:101", "DEMO:CSE:102", "DEMO:CSE:103"]}],
        "root": {
            "kind": "course_count",
            "node_id": "two-core",
            "count": 2,
            "selector": {"kind": "course_group", "node_id": "core-selector", "group_id": "core"},
        },
    }
    result = evaluate_program(program, snapshot(course("a", "DEMO:CSE:101"), course("b", "DEMO:CSE:102")))
    assert result.status == OutcomeStatus.SATISFIED
    assert result.root_outcome.satisfied_amount == 2


def test_credit_minimum_is_nonexclusive_aggregate():
    program = {
        "program_id": "demo:credits",
        "version": "1",
        "title": "Credits",
        "courses": [
            {"course_id": "DEMO:CSE:151", "units": 4, "tags": ["upper_division"]},
            {"course_id": "DEMO:CSE:152", "units": 4, "tags": ["upper_division"]},
        ],
        "root": {
            "kind": "all_of",
            "node_id": "root",
            "children": [
                {"kind": "exact_course", "node_id": "required", "course_id": "DEMO:CSE:151"},
                {
                    "kind": "credit_minimum",
                    "node_id": "upper-credits",
                    "credits": 8,
                    "selector": {"kind": "course_selector", "node_id": "upper-selector", "required_tags": ["upper_division"]},
                },
            ],
        },
    }
    result = evaluate_program(program, snapshot(course("a", "DEMO:CSE:151"), course("b", "DEMO:CSE:152")))
    assert result.status == OutcomeStatus.SATISFIED
    assert not any(d.code == "EVAL-W001" for d in result.diagnostics)


def test_in_progress_can_be_provisional():
    program = {
        "program_id": "demo:progress",
        "version": "1",
        "title": "Progress",
        "courses": [{"course_id": "DEMO:CSE:100", "units": 4}],
        "root": {"kind": "exact_course", "node_id": "required", "course_id": "DEMO:CSE:100"},
    }
    result = evaluate_program(program, snapshot(course("a", "DEMO:CSE:100", status="in_progress", grade=None)))
    assert result.status == OutcomeStatus.PROVISIONALLY_SATISFIED


def test_withdrawn_is_ineligible():
    program = {
        "program_id": "demo:withdrawn",
        "version": "1",
        "title": "Withdrawn",
        "courses": [{"course_id": "DEMO:CSE:100", "units": 4}],
        "root": {"kind": "exact_course", "node_id": "required", "course_id": "DEMO:CSE:100"},
    }
    result = evaluate_program(program, snapshot(course("a", "DEMO:CSE:100", status="withdrawn", grade=None, units=0)))
    assert result.status == OutcomeStatus.UNSATISFIED


def test_any_of_does_not_require_allocation_across_alternatives():
    program = {
        "program_id": "demo:any",
        "version": "1",
        "title": "Any",
        "courses": [{"course_id": "DEMO:CSE:151", "units": 4, "tags": ["upper_division", "ml"]}],
        "root": {
            "kind": "any_of",
            "node_id": "root",
            "children": [
                {"kind": "course_selector", "node_id": "upper", "required_tags": ["upper_division"]},
                {"kind": "course_selector", "node_id": "ml", "required_tags": ["ml"]},
            ],
        },
    }
    result = evaluate_program(program, snapshot(course("a", "DEMO:CSE:151")))
    assert result.status == OutcomeStatus.SATISFIED
    assert not any(d.code == "EVAL-W001" for d in result.diagnostics)


def test_at_least_joint_contention_requires_solver():
    program = {
        "program_id": "demo:at-least",
        "version": "1",
        "title": "At least",
        "courses": [{"course_id": "DEMO:CSE:151", "units": 4, "tags": ["upper_division", "ml"]}],
        "root": {
            "kind": "at_least",
            "node_id": "root",
            "count": 2,
            "children": [
                {"kind": "course_selector", "node_id": "upper", "required_tags": ["upper_division"]},
                {"kind": "course_selector", "node_id": "ml", "required_tags": ["ml"]},
            ],
        },
    }
    result = evaluate_program(program, snapshot(course("a", "DEMO:CSE:151")))
    assert result.status == OutcomeStatus.INDETERMINATE
    assert any(d.code == "EVAL-W001" for d in result.diagnostics)


def test_yaml_parse_error_has_source_location():
    parsed = parse_document("root: [\n", source_name="broken.yaml")
    assert parsed.data is None
    assert parsed.diagnostics[0].source is not None
    assert parsed.diagnostics[0].source.source_name == "broken.yaml"


def test_invalid_selector_range_is_structural_diagnostic():
    result = compile_program(
        {
            "program_id": "demo:bad-range",
            "version": "1",
            "title": "Bad range",
            "root": {"kind": "course_selector", "node_id": "selector", "min_number": 200, "max_number": 100},
        }
    )
    assert result.normalized_program is None
    assert any(d.code == "REQ-E000" for d in result.diagnostics)


def test_exact_course_must_exist_in_catalog():
    result = compile_program(
        {
            "program_id": "demo:unknown-course",
            "version": "1",
            "title": "Unknown course",
            "root": {"kind": "exact_course", "node_id": "required", "course_id": "DEMO:CSE:404"},
        }
    )
    assert result.normalized_program is None
    assert any(d.code == "REQ-E004" for d in result.diagnostics)


def test_course_count_distinct_by_course_does_not_double_count_repeats():
    from reqgraph.evidence import EvidencePolicySet, RepeatRule

    program = {
        "program_id": "demo:repeat-count",
        "version": "1",
        "title": "Repeat count",
        "courses": [{"course_id": "DEMO:CSE:100", "units": 4, "tags": ["core"]}],
        "root": {
            "kind": "course_count",
            "node_id": "two-courses",
            "count": 2,
            "distinct_by": "course",
            "selector": {"kind": "course_selector", "node_id": "core-selector", "required_tags": ["core"]},
        },
    }
    evidence = snapshot(course("a1", "DEMO:CSE:100", grade="B"), course("a2", "DEMO:CSE:100", grade="A"))
    policies = EvidencePolicySet(repeat_rule=RepeatRule.ALL_ATTEMPTS)
    result = evaluate_program(program, evidence, policies)
    assert result.status == OutcomeStatus.UNSATISFIED
    assert result.root_outcome.satisfied_amount == 1


def test_course_count_met_only_by_in_progress_is_provisional():
    program = {
        "program_id": "demo:provisional-count",
        "version": "1",
        "title": "Provisional count",
        "courses": [{"course_id": "DEMO:CSE:100", "units": 4, "tags": ["core"]}],
        "root": {
            "kind": "course_count",
            "node_id": "one-course",
            "count": 1,
            "selector": {"kind": "course_selector", "node_id": "core-selector", "required_tags": ["core"]},
        },
    }
    result = evaluate_program(program, snapshot(course("a", "DEMO:CSE:100", status="in_progress", grade=None)))
    assert result.status == OutcomeStatus.PROVISIONALLY_SATISFIED


def test_credit_threshold_met_only_by_in_progress_is_provisional():
    program = {
        "program_id": "demo:provisional-credits",
        "version": "1",
        "title": "Provisional credits",
        "courses": [{"course_id": "DEMO:CSE:100", "units": 4}],
        "root": {"kind": "credit_minimum", "node_id": "credits", "credits": 4},
    }
    result = evaluate_program(program, snapshot(course("a", "DEMO:CSE:100", status="in_progress", grade=None)))
    assert result.status == OutcomeStatus.PROVISIONALLY_SATISFIED


def test_at_most_with_unknown_possible_violation_is_indeterminate():
    program = {
        "program_id": "demo:at-most",
        "version": "1",
        "title": "At most",
        "courses": [
            {"course_id": "DEMO:CSE:100", "units": 4},
            {"course_id": "DEMO:CSE:101", "units": 4},
        ],
        "root": {
            "kind": "at_most",
            "node_id": "root",
            "count": 1,
            "children": [
                {"kind": "exact_course", "node_id": "one", "course_id": "DEMO:CSE:100"},
                {"kind": "exact_course", "node_id": "two", "course_id": "DEMO:CSE:101", "constraints": {"minimum_grade": "C"}},
            ],
        },
    }
    result = evaluate_program(program, snapshot(course("a", "DEMO:CSE:100"), course("b", "DEMO:CSE:101", grade=None)))
    assert result.status == OutcomeStatus.INDETERMINATE
