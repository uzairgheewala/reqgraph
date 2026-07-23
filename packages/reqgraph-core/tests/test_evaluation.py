from reqgraph.evaluation import OutcomeStatus, evaluate_program
from reqgraph.evidence import EvidenceSnapshot


def test_simple_program_satisfied(simple_program_data, simple_evidence_data):
    result = evaluate_program(simple_program_data, EvidenceSnapshot.model_validate(simple_evidence_data))
    assert result.status == OutcomeStatus.SATISFIED
    assert result.root_outcome is not None
    assert len(result.root_outcome.child_outcomes) == 2


def test_missing_course_unsatisfied(simple_program_data, simple_evidence_data):
    simple_evidence_data["items"] = simple_evidence_data["items"][:1]
    result = evaluate_program(simple_program_data, EvidenceSnapshot.model_validate(simple_evidence_data))
    assert result.status == OutcomeStatus.UNSATISFIED


def test_contested_evidence_requires_allocation():
    program = {
        "program_id": "demo:contested", "version": "1", "title": "Contested",
        "courses": [{"course_id": "DEMO:CSE:151B", "version": "1", "units": 4, "tags": ["upper_division", "ml"]}],
        "root": {"kind": "all_of", "node_id": "root", "children": [
            {"kind": "course_selector", "node_id": "broad", "required_tags": ["upper_division"]},
            {"kind": "course_selector", "node_id": "narrow", "required_tags": ["ml"]},
        ]},
    }
    evidence = EvidenceSnapshot.model_validate({
        "snapshot_id": "s:1", "version": "1", "student_id": "u:1",
        "items": [{"evidence_id": "a:1", "course_id": "DEMO:CSE:151B", "status": "completed", "grade": "A", "units_earned": 4}],
    })
    result = evaluate_program(program, evidence)
    assert result.status == OutcomeStatus.INDETERMINATE
    assert any(d.code == "EVAL-W001" for d in result.diagnostics)
