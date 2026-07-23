from pathlib import Path
import json

from reqgraph.schemas import schema_registry
from reqgraph_scenarios.schemas import scenario_schema_registry

root = Path(__file__).resolve().parents[1] / "schemas"
registry = {**schema_registry(), **scenario_schema_registry()}
for name, schema in registry.items():
    target = root / f"{name}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(schema, indent=2), encoding="utf-8")
    print(target)
