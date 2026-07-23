from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from reqgraph.compiler import compile_program
from reqgraph.evaluation import evaluate_program
from reqgraph.evidence import EvidenceSnapshot


def _load(path: str):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(prog="reqgraph")
    sub = parser.add_subparsers(dest="command", required=True)
    compile_cmd = sub.add_parser("compile")
    compile_cmd.add_argument("program")
    evaluate_cmd = sub.add_parser("evaluate")
    evaluate_cmd.add_argument("program")
    evaluate_cmd.add_argument("evidence")
    args = parser.parse_args()

    if args.command == "compile":
        result = compile_program(_load(args.program))
    else:
        result = evaluate_program(_load(args.program), EvidenceSnapshot.model_validate(_load(args.evidence)))
    print(json.dumps(result.model_dump(mode="json", exclude_none=True), indent=2))
