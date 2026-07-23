from __future__ import annotations

import pytest


@pytest.fixture
def simple_program_data():
    return {
        "schema_version": "requirement-program.v1",
        "program_id": "demo:bs",
        "version": "1",
        "title": "Demo BS",
        "courses": [
            {"course_id": "DEMO:DSC:180A", "version": "1", "title": "Capstone A", "units": 4, "level": 180, "tags": ["upper_division"]},
            {"course_id": "DEMO:DSC:180B", "version": "1", "title": "Capstone B", "units": 4, "level": 180, "tags": ["upper_division"]},
        ],
        "groups": [],
        "root": {
            "kind": "all_of",
            "node_id": "degree-root",
            "children": [
                {"kind": "exact_course", "node_id": "capstone-a", "course_id": "DEMO:DSC:180A", "constraints": {"minimum_grade": "C-"}},
                {"kind": "exact_course", "node_id": "capstone-b", "course_id": "DEMO:DSC:180B", "constraints": {"minimum_grade": "C-"}},
            ],
        },
    }


@pytest.fixture
def simple_evidence_data():
    return {
        "schema_version": "evidence-snapshot.v1",
        "snapshot_id": "snapshot:1",
        "version": "1",
        "student_id": "student:1",
        "items": [
            {"kind": "course_attempt", "evidence_id": "attempt:a", "course_id": "DEMO:DSC:180A", "status": "completed", "grade": "A", "units_earned": 4},
            {"kind": "course_attempt", "evidence_id": "attempt:b", "course_id": "DEMO:DSC:180B", "status": "completed", "grade": "B+", "units_earned": 4},
        ],
    }
