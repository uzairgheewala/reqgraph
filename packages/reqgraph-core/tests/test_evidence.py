from reqgraph.evidence import EvidencePolicySet, EvidenceSnapshot, RepeatRule
from reqgraph.normalization import normalize_evidence


def test_highest_grade_repeat_wins():
    snapshot = EvidenceSnapshot.model_validate({
        "snapshot_id": "s:1", "version": "1", "student_id": "u:1",
        "items": [
            {"evidence_id": "a:1", "course_id": "CSE:100", "status": "completed", "grade": "C", "units_earned": 4},
            {"evidence_id": "a:2", "course_id": "CSE:100", "status": "completed", "grade": "A", "units_earned": 4},
        ],
    })
    result = normalize_evidence(snapshot, EvidencePolicySet(repeat_rule=RepeatRule.HIGHEST_GRADE))
    assert len(result.canonical_items) == 1
    assert result.canonical_items[0].grade == "A"
    assert result.canonical_items[0].selected_attempt_ids == ("a:2",)
