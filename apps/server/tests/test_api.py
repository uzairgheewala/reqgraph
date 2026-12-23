import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

import pytest

Client = pytest.importorskip("django.test").Client


def test_health() -> None:
    response = Client().get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_compile_api(simple_program_data: dict[str, Any]) -> None:
    response = Client().post("/api/compiler/compile", data=json.dumps({"program": simple_program_data}), content_type="application/json")
    assert response.status_code == 200
    assert response.json()["status"] == "valid"


def test_evaluate_api(simple_program_data: dict[str, Any], simple_evidence_data: dict[str, Any]) -> None:
    response = Client().post("/api/evaluate", data=json.dumps({"program": simple_program_data, "evidence": simple_evidence_data}), content_type="application/json")
    assert response.status_code == 200
    assert response.json()["status"] == "satisfied"


def _alternating_path_payload() -> tuple[dict[str, Any], dict[str, Any]]:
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


def test_solve_api_uses_matching() -> None:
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


def test_compare_api_exposes_greedy_divergence() -> None:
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


def test_allocation_problem_api_reports_backend_support() -> None:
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


def _milestone_c_payload() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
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


def test_audit_api_returns_certificate_explanations_and_contributions() -> None:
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


def test_policy_and_exception_overlay_endpoints() -> None:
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


def test_scenario_corpus_and_execution_endpoints() -> None:
    client = Client()
    corpus_response = client.get("/api/scenarios/corpus")
    assert corpus_response.status_code == 200
    scenarios = corpus_response.json()["scenarios"]
    assert len(scenarios) >= 12
    alternating = next(item for item in scenarios if item["scenario_id"] == "ALC-002")

    run_response = client.post(
        "/api/scenarios/run",
        data=json.dumps({"scenario": alternating}),
        content_type="application/json",
    )
    assert run_response.status_code == 200
    payload = run_response.json()
    assert payload["status"] == "passed"
    assert "alternating_path" in payload["coverage"]["eligibility_motifs"]
    assert payload["oracle"]["passed"] is True


def test_scenario_generation_transformation_and_universe_endpoints() -> None:
    client = Client()
    generated_response = client.post(
        "/api/scenarios/generate",
        data=json.dumps(
            {
                "generator": {
                    "generator_id": "api-generator",
                    "requirement_count": 2,
                    "evidence_count": 2,
                    "motif": "alternating_path",
                    "seed": 9,
                }
            }
        ),
        content_type="application/json",
    )
    assert generated_response.status_code == 200
    scenario = generated_response.json()
    assert scenario["construction"]["kernel"]["kernel_id"].endswith("alternating_path")

    transform_response = client.post(
        "/api/scenarios/transform",
        data=json.dumps(
            {
                "scenario": scenario,
                "transformation": {
                    "kind": "add_irrelevant_evidence",
                    "relation": "equivalent",
                    "parameters": {},
                },
            }
        ),
        content_type="application/json",
    )
    assert transform_response.status_code == 200
    assert len(transform_response.json()["construction"]["kernel"]["evidence"]) == 3

    universe_response = client.post(
        "/api/universe/enumerate",
        data=json.dumps({"spec": {"requirement_count": 2, "evidence_count": 2}}),
        content_type="application/json",
    )
    assert universe_response.status_code == 200
    universe = universe_response.json()
    assert universe["labeled_graph_count"] == 16
    assert universe["non_isomorphic_graph_count"] == 4


def test_coverage_api_finds_all_builtin_families() -> None:
    client = Client()
    scenarios = client.get("/api/scenarios/corpus").json()["scenarios"]
    ledger_response = client.post(
        "/api/coverage/ledger",
        data=json.dumps({"scenarios": scenarios}),
        content_type="application/json",
    )
    assert ledger_response.status_code == 200
    assert set(ledger_response.json()["family_counts"]) == {
        "REQ", "ELG", "ALC", "CON", "AGG", "EVD",
        "POL", "EXC", "VER", "UNK", "OBJ", "EXP",
    }

    plan_response = client.post(
        "/api/coverage/plan",
        data=json.dumps({"scenarios": scenarios}),
        content_type="application/json",
    )
    assert plan_response.status_code == 200
    assert plan_response.json()["missing_families"] == []


def test_milestone_e_benchmark_and_compatibility_endpoints() -> None:
    client = Client()
    benchmark = client.post(
        "/api/benchmarks/run",
        data=json.dumps(
            {
                "spec": {
                    "suite_name": "api-smoke",
                    "scenario_ids": ["REQ-001"],
                    "warmups": 0,
                    "iterations": 1,
                }
            }
        ),
        content_type="application/json",
    )
    assert benchmark.status_code == 200
    assert benchmark.json()["cases"][0]["last_trace"]["stages"]

    manifest = client.get("/api/compatibility/manifest")
    assert manifest.status_code == 200
    assert "trace-bundle.v1" in manifest.json()["public_schemas"]


def test_milestone_e_durable_operation_api() -> None:
    import time

    client = Client()
    response = client.post(
        "/api/operations/submit",
        data=json.dumps(
            {
                "kind": "benchmark",
                "payload": {
                    "spec": {
                        "suite_name": "queued-api-smoke",
                        "scenario_ids": ["REQ-001"],
                        "warmups": 0,
                        "iterations": 1,
                    }
                },
                "idempotency_key": f"api-test-{time.time_ns()}",
            }
        ),
        content_type="application/json",
    )
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    deadline = time.monotonic() + 5
    payload = None
    while time.monotonic() < deadline:
        payload = client.get(f"/api/operations/{job_id}").json()
        if payload["status"] in {"succeeded", "failed", "cancelled"}:
            break
        time.sleep(0.02)
    assert payload is not None and payload["status"] == "succeeded"
    artifacts = client.get(f"/api/operations/{job_id}/artifacts").json()["artifacts"]
    assert {item["kind"] for item in artifacts} == {"result", "trace"}


def test_submission_replay_and_conflict(simple_program_data: dict[str, Any]) -> None:
    client = Client()
    operation = {
        "kind": "compile",
        "payload": {"program": simple_program_data},
        "idempotency_key": "compiler-key",
    }
    url = "/api/operations/submit"
    start = Barrier(4)

    def submit() -> tuple[int, bool, str]:
        start.wait(timeout=10)
        response = Client().post(url, data=operation, content_type="application/json")
        data = response.json()
        return response.status_code, data["created"], data["job_id"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(submit) for _ in range(4)]
        replies = [future.result(timeout=15) for future in futures]
    assert sorted((code, created) for code, created, _ in replies) == [
        (200, False), (200, False), (200, False), (202, True)
    ]
    assert len({job_id for _, _, job_id in replies}) == 1
    changed = {**operation, "payload": {"program": {**simple_program_data, "version": "2"}}}
    conflict = client.post(url, data=changed, content_type="application/json")
    assert conflict.status_code == 409
    assert conflict.json()["error"] == "idempotency_conflict"
    assert len(client.get("/api/operations").json()["jobs"]) == 1
