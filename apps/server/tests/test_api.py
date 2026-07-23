import os

import pytest

django = pytest.importorskip("django")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

import json
from django.test import Client


def test_health():
    response = Client().get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_compile_api(simple_program_data):
    response = Client().post("/api/compiler/compile", data=json.dumps({"program": simple_program_data}), content_type="application/json")
    assert response.status_code == 200
    assert response.json()["status"] == "valid"


def test_evaluate_api(simple_program_data, simple_evidence_data):
    response = Client().post("/api/evaluate", data=json.dumps({"program": simple_program_data, "evidence": simple_evidence_data}), content_type="application/json")
    assert response.status_code == 200
    assert response.json()["status"] == "satisfied"


def _alternating_path_payload():
    program = {
        "program_id": "demo:alternating-path",
        "version": "1",
        "title": "Alternating path",
        "courses": [
            {"course_id": "DEMO:CSE:151B", "units": 4, "tags": ["upper_division", "ml"]},
            {"course_id": "DEMO:PHIL:174", "units": 4, "tags": ["upper_division"]},
        ],
        "root": {
            "kind": "all_of",
            "node_id": "root",
            "children": [
                {"kind": "course_selector", "node_id": "broad", "required_tags": ["upper_division"]},
                {"kind": "course_selector", "node_id": "narrow", "required_tags": ["ml"]},
            ],
        },
    }
    evidence = {
        "snapshot_id": "snapshot:alternating-path",
        "version": "1",
        "student_id": "student:1",
        "items": [
            {"evidence_id": "attempt:flexible", "course_id": "DEMO:CSE:151B", "status": "completed", "grade": "A", "units_earned": 4},
            {"evidence_id": "attempt:general", "course_id": "DEMO:PHIL:174", "status": "completed", "grade": "A", "units_earned": 4},
        ],
    }
    return program, evidence


def test_solve_api_uses_matching():
    program, evidence = _alternating_path_payload()
    response = Client().post(
        "/api/solvers/run",
        data=json.dumps({"program": program, "evidence": evidence, "backend": "auto"}),
        content_type="application/json",
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "satisfied"
    assert payload["run"]["backend_selected"] == "matching"
    assert payload["run"]["validation"]["valid"] is True


def test_compare_api_exposes_greedy_divergence():
    program, evidence = _alternating_path_payload()
    response = Client().post(
        "/api/solvers/compare",
        data=json.dumps(
            {
                "program": program,
                "evidence": evidence,
                "backends": ["greedy", "exhaustive", "matching"],
            }
        ),
        content_type="application/json",
    )
    assert response.status_code == 200
    codes = {item["code"] for item in response.json()["comparison"]["divergences"]}
    assert "SOLVER_STATUS_DIVERGENCE" in codes


def test_allocation_problem_api_reports_backend_support():
    program, evidence = _alternating_path_payload()
    response = Client().post(
        "/api/allocations/build",
        data=json.dumps({"program": program, "evidence": evidence}),
        content_type="application/json",
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["topology"] == "bipartite_matching"
    assert payload["backend_support"]["matching"]["supported"] is True
