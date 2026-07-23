from __future__ import annotations

import ast
from pathlib import Path

from reqgraph_scenarios.schemas import scenario_schema_registry


def test_scenario_schemas_export() -> None:
    schemas = scenario_schema_registry()
    assert "scenario.v1" in schemas
    assert "semantic-kernel.v1" in schemas
    assert "bounded-universe-result.v1" in schemas
    assert schemas["scenario.v1"]["title"] == "ScenarioSpec"


def test_core_does_not_import_scenario_package() -> None:
    core = Path(__file__).resolve().parents[2] / "reqgraph-core" / "src" / "reqgraph"
    offenders: list[str] = []
    for target in core.rglob("*.py"):
        tree = ast.parse(target.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                if any(alias.name.startswith("reqgraph_scenarios") for alias in node.names):
                    offenders.append(str(target))
            elif isinstance(node, ast.ImportFrom):
                if (node.module or "").startswith("reqgraph_scenarios"):
                    offenders.append(str(target))
    assert offenders == []
