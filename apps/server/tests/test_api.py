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
