from reqgraph.compiler import compile_program
from reqgraph.eligibility import EligibilityState, build_eligibility_graph
from reqgraph.evidence import EvidenceSnapshot


def test_grade_rejection_is_explained(simple_program_data):
    compiled = compile_program(simple_program_data)
    evidence = EvidenceSnapshot.model_validate({
        "snapshot_id": "s:1", "version": "1", "student_id": "u:1",
        "items": [{"evidence_id": "a:1", "course_id": "DEMO:DSC:180A", "status": "completed", "grade": "D", "units_earned": 4}],
    })
    graph = build_eligibility_graph(compiled.normalized_program, evidence)
    edge = next(e for e in graph.edges if e.requirement_id == "capstone-a")
    assert edge.state == EligibilityState.INELIGIBLE
    assert any(f.predicate == "minimum_grade" and f.state == EligibilityState.INELIGIBLE for f in edge.facts)


def test_missing_grade_is_unknown(simple_program_data):
    compiled = compile_program(simple_program_data)
    evidence = EvidenceSnapshot.model_validate({
        "snapshot_id": "s:1", "version": "1", "student_id": "u:1",
        "items": [{"evidence_id": "a:1", "course_id": "DEMO:DSC:180A", "status": "completed", "units_earned": 4}],
    })
    graph = build_eligibility_graph(compiled.normalized_program, evidence)
    edge = next(e for e in graph.edges if e.requirement_id == "capstone-a")
    assert edge.state == EligibilityState.UNKNOWN
