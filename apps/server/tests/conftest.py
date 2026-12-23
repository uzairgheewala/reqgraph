from __future__ import annotations

import atexit
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest


@pytest.fixture(autouse=True)
def isolated_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    django = pytest.importorskip("django")
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings")
    database = tmp_path / "django.sqlite3"
    monkeypatch.setenv("REQGRAPH_DJANGO_DB", str(database))
    monkeypatch.setenv("REQGRAPH_RUNTIME_DB", str(tmp_path / "runtime.sqlite3"))
    django.setup()

    from api import runtime
    from django.conf import settings  # type: ignore[import-untyped]
    from django.db import connections  # type: ignore[import-untyped]

    # Django caches the default connection settings after the first setup.
    connection = connections["default"]
    connection.close()
    monkeypatch.setitem(connection.settings_dict, "NAME", database)
    monkeypatch.setattr(settings, "ALLOWED_HOSTS", [*settings.ALLOWED_HOSTS, "testserver"])
    monkeypatch.setattr(runtime, "_MANAGER", None)
    try:
        yield
    finally:
        manager = runtime._MANAGER
        if manager is not None:
            atexit.unregister(manager.shutdown)
            manager.shutdown()
        connections.close_all()


@pytest.fixture
def simple_program_data() -> dict[str, Any]:
    return {
        "schema_version": "requirement-program.v1",
        "program_id": "demo:bs",
        "version": "1",
        "title": "Demo BS",
        "courses": [
            {"course_id": "DEMO:DSC:180A", "version": "1", "units": 4},
            {"course_id": "DEMO:DSC:180B", "version": "1", "units": 4},
        ],
        "root": {
            "kind": "all_of",
            "node_id": "degree-root",
            "children": [
                {"kind": "exact_course", "node_id": "capstone-a", "course_id": "DEMO:DSC:180A"},
                {"kind": "exact_course", "node_id": "capstone-b", "course_id": "DEMO:DSC:180B"},
            ],
        },
    }


@pytest.fixture
def simple_evidence_data() -> dict[str, Any]:
    return {
        "schema_version": "evidence-snapshot.v1",
        "snapshot_id": "snapshot:1",
        "version": "1",
        "student_id": "student:1",
        "items": [
            {"evidence_id": "attempt:a", "course_id": "DEMO:DSC:180A", "status": "completed", "grade": "A", "units_earned": 4},
            {"evidence_id": "attempt:b", "course_id": "DEMO:DSC:180B", "status": "completed", "grade": "B+", "units_earned": 4},
        ],
    }
