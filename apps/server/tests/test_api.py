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


def _milestone_c_payload():
    program = {
        "program_id": "demo:major-minor",
        "version": "1",
        "title": "Major and minor",
        "catalog_id": "catalog:2026",
        "courses": [
            {
                "course_id": "DEMO:CSE:151B",
                "version": "1",
                "subject": "CSE",
                "number": "151B",
                "units": 4,
                "tags": ["upper_division", "ml"],
            }
        ],
        "root": {
            "kind": "all_of",
            "node_id": "root",
            "children": [
                {
                    "kind": "exact_course",
                    "node_id": "major-core",
                    "scope_id": "major",
                    "course_id": "DEMO:CSE:151B",
                },
                {
                    "kind": "course_selector",
                    "node_id": "minor-elective",
                    "scope_id": "minor",
                    "required_tags": ["upper_division"],
                },
                {
                    "kind": "credit_minimum",
                    "node_id": "degree-credits",
                    "scope_id": "degree",
                    "credits": 4,
                },
            ],
        },
    }
    evidence = {
        "snapshot_id": "snapshot:overlap",
        "version": "1",
        "student_id": "student:1",
        "items": [
            {
                "evidence_id": "attempt:flexible",
                "course_id": "DEMO:CSE:151B",
                "status": "completed",
                "grade": "A",
                "units_earned": 4,
            }
        ],
    }
    policies = {
        "overlap_rules": [
            {
                "rule_id": "major-minor-overlap",
                "left_scope_id": "major",
                "right_scope_id": "minor",
            }
        ]
    }
    exceptions = {
        "exception_set_id": "exceptions:sharing",
        "version": "1",
        "exceptions": [
            {
                "kind": "sharing_permission",
                "exception_id": "exception:share",
                "left_scope_id": "major",
                "right_scope_id": "minor",
                "evidence_id": "attempt:flexible",
            }
        ],
    }
    return program, evidence, policies, exceptions


def test_audit_api_returns_certificate_explanations_and_contributions():
    program, evidence, policies, exceptions = _milestone_c_payload()
    response = Client().post(
        "/api/audits/run",
        data=json.dumps(
            {
                "program": program,
                "evidence": evidence,
                "policies": policies,
                "exceptions": exceptions,
                "backend": "exhaustive",
                "context": {"as_of": "2026-07-01"},
            }
        ),
        content_type="application/json",
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "satisfied"
    assert payload["certificate"]["validation_passed"] is True
    assert payload["contribution_ledger"]["overlap_observations"][0]["count"] == 1
    assert payload["explanation_graph"]["root_fact_ids"]


def test_policy_and_exception_overlay_endpoints():
    program, evidence, policies, exceptions = _milestone_c_payload()
    policy_response = Client().post(
        "/api/policies/resolve",
        data=json.dumps({"policies": policies, "context": {"as_of": "2026-07-01"}}),
        content_type="application/json",
    )
    assert policy_response.status_code == 200
    assert policy_response.json()["effective_policy"]["overlap_rules"][0]["rule_id"] == "major-minor-overlap"

    exception_response = Client().post(
        "/api/exceptions/apply",
        data=json.dumps(
            {
                "program": program,
                "evidence": evidence,
                "exceptions": exceptions,
                "context": {"as_of": "2026-07-01"},
            }
        ),
        content_type="application/json",
    )
    assert exception_response.status_code == 200
    assert exception_response.json()["sharing_permissions"][0]["exception_id"] == "exception:share"
