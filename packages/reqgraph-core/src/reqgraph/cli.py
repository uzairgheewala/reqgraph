from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from reqgraph.compiler import compile_program
from reqgraph.evaluation import evaluate_program
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.solvers.service import compare_program, solve_program


def _load(path: str):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _dump(result) -> None:
    print(json.dumps(result.model_dump(mode="json", exclude_none=True), indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(prog="reqgraph")
    sub = parser.add_subparsers(dest="command", required=True)

    compile_cmd = sub.add_parser("compile")
    compile_cmd.add_argument("program")

    evaluate_cmd = sub.add_parser("evaluate")
    evaluate_cmd.add_argument("program")
    evaluate_cmd.add_argument("evidence")

    solve_cmd = sub.add_parser("solve")
    solve_cmd.add_argument("program")
    solve_cmd.add_argument("evidence")
    solve_cmd.add_argument(
        "--backend",
        choices=["auto", "greedy", "exhaustive", "matching", "cp_sat"],
        default="auto",
    )

    compare_cmd = sub.add_parser("compare")
    compare_cmd.add_argument("program")
    compare_cmd.add_argument("evidence")
    compare_cmd.add_argument(
        "--backends",
        nargs="+",
        choices=["greedy", "exhaustive", "matching", "cp_sat"],
        default=["greedy", "exhaustive", "matching", "cp_sat"],
    )

    args = parser.parse_args()
    if args.command == "compile":
        result = compile_program(_load(args.program))
    else:
        evidence = EvidenceSnapshot.model_validate(_load(args.evidence))
        if args.command == "evaluate":
            result = evaluate_program(_load(args.program), evidence)
        elif args.command == "solve":
            result = solve_program(_load(args.program), evidence, backend=args.backend)
        else:
            from reqgraph.allocation import SolverBackendName

            result = compare_program(
                _load(args.program),
                evidence,
                backends=tuple(SolverBackendName(value) for value in args.backends),
            )
    _dump(result)


if __name__ == "__main__":
    main()
