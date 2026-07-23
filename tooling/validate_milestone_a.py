from __future__ import annotations

import json
from pathlib import Path

import yaml

from reqgraph.compiler import compile_program
from reqgraph.evaluation import OutcomeStatus, evaluate_program
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.schemas import schema_registry

ROOT = Path(__file__).resolve().parents[1]


def load_yaml(relative: str):
    return yaml.safe_load((ROOT / relative).read_text(encoding="utf-8"))


def main() -> None:
    program = load_yaml("examples/minimal/program.yaml")
    evidence = EvidenceSnapshot.model_validate(load_yaml("examples/minimal/evidence.yaml"))

    compilation = compile_program(program)
    if compilation.normalized_program is None:
        raise SystemExit("Minimal program failed compilation")

    evaluation = evaluate_program(program, evidence)
    if evaluation.status != OutcomeStatus.SATISFIED:
        raise SystemExit(f"Expected satisfied evaluation, received {evaluation.status}")

    schemas = schema_registry()
    expected_schemas = {
        "requirement-program.v1",
        "evidence-snapshot.v1",
        "compilation-artifact.v1",
        "eligibility-graph.v1",
        "evaluation-result.v1",
    }
    missing_schemas = expected_schemas - schemas.keys()
    if missing_schemas:
        raise SystemExit(f"Milestone A schemas missing: {sorted(missing_schemas)}")

    print(
        json.dumps(
            {
                "status": "passed",
                "compilation_fingerprint": compilation.semantic_fingerprint,
                "evaluation_fingerprint": evaluation.semantic_fingerprint,
                "schema_count": len(schemas),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
