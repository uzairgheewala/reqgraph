from __future__ import annotations

import json
from pathlib import Path

import yaml

from reqgraph.allocation import SolverBackendName
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.outcomes import OutcomeStatus
from reqgraph.schemas import schema_registry
from reqgraph.solvers.service import compare_program, solve_program

ROOT = Path(__file__).resolve().parents[1]


def load_yaml(relative: str):
    return yaml.safe_load((ROOT / relative).read_text(encoding="utf-8"))


def main() -> None:
    program = load_yaml("examples/adversarial/alternating-path-program.yaml")
    evidence = EvidenceSnapshot.model_validate(
        load_yaml("examples/adversarial/alternating-path-evidence.yaml")
    )

    greedy = solve_program(program, evidence, backend=SolverBackendName.GREEDY)
    exhaustive = solve_program(program, evidence, backend=SolverBackendName.EXHAUSTIVE)
    matching = solve_program(program, evidence, backend=SolverBackendName.MATCHING)
    automatic = solve_program(program, evidence, backend=SolverBackendName.AUTO)

    if greedy.status != OutcomeStatus.UNSATISFIED:
        raise SystemExit("Expected the canonical first-fit greedy counterexample to fail")
    for name, result in {
        "exhaustive": exhaustive,
        "matching": matching,
        "auto": automatic,
    }.items():
        if result.status != OutcomeStatus.SATISFIED:
            raise SystemExit(f"Expected {name} to satisfy the alternating-path case")
        if result.run is None or result.run.validation is None or not result.run.validation.valid:
            raise SystemExit(f"Expected {name} solution to pass independent validation")

    if automatic.run.backend_selected != SolverBackendName.MATCHING:
        raise SystemExit("Expected automatic selection to choose matching")

    comparison = compare_program(
        program,
        evidence,
        backends=(
            SolverBackendName.GREEDY,
            SolverBackendName.EXHAUSTIVE,
            SolverBackendName.MATCHING,
        ),
    )
    divergence_codes = {
        item.code for item in comparison.comparison.divergences
    }
    if "SOLVER_STATUS_DIVERGENCE" not in divergence_codes:
        raise SystemExit("Expected comparison to detect greedy status divergence")

    schemas = schema_registry()
    expected = {
        "requirement-program.v1",
        "evidence-snapshot.v1",
        "compilation-artifact.v1",
        "eligibility-graph.v1",
        "evaluation-result.v1",
        "allocation-problem.v1",
        "allocation-solution.v1",
        "solution-set.v1",
        "solution-validation.v1",
        "allocation-run.v1",
        "solver-comparison.v1",
        "program-solve-result.v1",
        "program-solver-comparison.v1",
    }
    missing = expected - schemas.keys()
    if missing:
        raise SystemExit(f"Milestone B schemas missing from registry: {sorted(missing)}")

    print(
        json.dumps(
            {
                "status": "passed",
                "auto_backend": automatic.run.backend_selected.value,
                "matching_assignment": matching.run.solution_set.primary.canonical_key,
                "schema_count": len(schemas),
                "divergences": sorted(divergence_codes),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
