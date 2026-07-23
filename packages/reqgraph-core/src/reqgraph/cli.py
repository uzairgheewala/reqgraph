from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import yaml

from reqgraph.allocation import ObjectiveProfile, SolveLimits, SolverBackendName
from reqgraph.audit import replay_audit, run_audit
from reqgraph.benchmarking import (
    BenchmarkCase,
    BenchmarkReport,
    compare_benchmark_reports,
    run_benchmark_suite,
)
from reqgraph.compatibility import (
    build_compatibility_manifest,
    compare_schema_registries,
)
from reqgraph.certificates import AuditCertificate, compare_certificates
from reqgraph.compiler import compile_program
from reqgraph.evaluation import evaluate_program
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.exceptions import ExceptionSetVersion
from reqgraph.policies import AcademicPolicySet, PolicyStack
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.schemas import schema_registry
from reqgraph.solvers.service import compare_program, solve_program
from reqgraph.temporal import TemporalContext


def _load(path: str | None):
    if path is None:
        return None
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _dump(result) -> None:
    print(json.dumps(result.model_dump(mode="json", exclude_none=True), indent=2))


def _add_semantic_options(command: argparse.ArgumentParser) -> None:
    command.add_argument("--policies")
    command.add_argument("--policy-stack")
    command.add_argument("--exceptions")
    command.add_argument("--as-of")


def _semantic_inputs(args):
    policies = AcademicPolicySet.model_validate(_load(args.policies) or {})
    stack_data = _load(args.policy_stack)
    exception_data = _load(args.exceptions)
    context = TemporalContext(
        as_of=date.fromisoformat(args.as_of) if args.as_of else date.today()
    )
    return (
        policies,
        PolicyStack.model_validate(stack_data) if stack_data else None,
        ExceptionSetVersion.model_validate(exception_data) if exception_data else None,
        context,
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="reqgraph")
    sub = parser.add_subparsers(dest="command", required=True)

    compile_cmd = sub.add_parser("compile")
    compile_cmd.add_argument("program")

    evaluate_cmd = sub.add_parser("evaluate")
    evaluate_cmd.add_argument("program")
    evaluate_cmd.add_argument("evidence")
    _add_semantic_options(evaluate_cmd)

    solve_cmd = sub.add_parser("solve")
    solve_cmd.add_argument("program")
    solve_cmd.add_argument("evidence")
    solve_cmd.add_argument(
        "--backend",
        choices=["auto", "greedy", "exhaustive", "matching", "cp_sat"],
        default="auto",
    )
    _add_semantic_options(solve_cmd)

    compare_cmd = sub.add_parser("compare")
    compare_cmd.add_argument("program")
    compare_cmd.add_argument("evidence")
    compare_cmd.add_argument(
        "--backends",
        nargs="+",
        choices=["greedy", "exhaustive", "matching", "cp_sat"],
        default=["greedy", "exhaustive", "matching", "cp_sat"],
    )
    _add_semantic_options(compare_cmd)

    audit_cmd = sub.add_parser("audit")
    audit_cmd.add_argument("program")
    audit_cmd.add_argument("evidence")
    audit_cmd.add_argument(
        "--backend",
        choices=["auto", "greedy", "exhaustive", "matching", "cp_sat"],
        default="auto",
    )
    audit_cmd.add_argument("--certificate-output")
    _add_semantic_options(audit_cmd)

    replay_cmd = sub.add_parser("replay")
    replay_cmd.add_argument("certificate")
    replay_cmd.add_argument("program")
    replay_cmd.add_argument("evidence")
    replay_cmd.add_argument(
        "--backend",
        choices=["auto", "greedy", "exhaustive", "matching", "cp_sat"],
        default="auto",
    )
    replay_cmd.add_argument("--policies")
    replay_cmd.add_argument("--policy-stack")
    replay_cmd.add_argument("--exceptions")


    benchmark_cmd = sub.add_parser("benchmark")
    benchmark_cmd.add_argument("program")
    benchmark_cmd.add_argument("evidence")
    benchmark_cmd.add_argument("--backend", choices=["auto", "greedy", "exhaustive", "matching", "cp_sat"], default="auto")
    benchmark_cmd.add_argument("--warmups", type=int, default=1)
    benchmark_cmd.add_argument("--iterations", type=int, default=5)
    benchmark_cmd.add_argument("--output")
    _add_semantic_options(benchmark_cmd)

    compare_bench_cmd = sub.add_parser("compare-benchmarks")
    compare_bench_cmd.add_argument("baseline")
    compare_bench_cmd.add_argument("candidate")
    compare_bench_cmd.add_argument("--threshold-percent", type=float, default=20.0)

    compat_manifest_cmd = sub.add_parser("compatibility-manifest")
    compat_manifest_cmd.add_argument("--output")

    compat_report_cmd = sub.add_parser("compatibility-report")
    compat_report_cmd.add_argument("baseline")
    compat_report_cmd.add_argument("candidate", nargs="?")

    compare_cert_cmd = sub.add_parser("compare-certificates")
    compare_cert_cmd.add_argument("left")
    compare_cert_cmd.add_argument("right")

    args = parser.parse_args()
    if args.command == "compile":
        result = compile_program(_load(args.program))
    elif args.command == "compatibility-manifest":
        result = build_compatibility_manifest(schema_registry())
        if args.output:
            Path(args.output).write_text(
                json.dumps(result.model_dump(mode="json", exclude_none=True), indent=2),
                encoding="utf-8",
            )
    elif args.command == "compatibility-report":
        baseline = _load(args.baseline)
        candidate = _load(args.candidate) if args.candidate else schema_registry()
        result = compare_schema_registries(baseline, candidate)
    elif args.command == "compare-benchmarks":
        result = compare_benchmark_reports(
            BenchmarkReport.model_validate(_load(args.baseline)),
            BenchmarkReport.model_validate(_load(args.candidate)),
            threshold_percent=args.threshold_percent,
        )
    elif args.command == "compare-certificates":
        result = compare_certificates(
            AuditCertificate.model_validate(_load(args.left)),
            AuditCertificate.model_validate(_load(args.right)),
        )
    else:
        evidence = EvidenceSnapshot.model_validate(_load(args.evidence))
        if args.command == "replay":
            policies = AcademicPolicySet.model_validate(_load(args.policies) or {})
            stack_data = _load(args.policy_stack)
            exception_data = _load(args.exceptions)
            result = replay_audit(
                AuditCertificate.model_validate(_load(args.certificate)),
                _load(args.program),
                evidence,
                policies,
                policy_stack=PolicyStack.model_validate(stack_data) if stack_data else None,
                exceptions=(
                    ExceptionSetVersion.model_validate(exception_data)
                    if exception_data
                    else None
                ),
                backend=args.backend,
            )
        else:
            policies, policy_stack, exceptions, context = _semantic_inputs(args)
            if args.command == "benchmark":
                program = RequirementProgramVersion.model_validate(_load(args.program))
                case = BenchmarkCase(
                    case_id=f"cli:{program.program_id}",
                    title=program.title,
                    program=program,
                    evidence=evidence,
                    policies=policies,
                    policy_stack=policy_stack,
                    exceptions=exceptions or ExceptionSetVersion(),
                    context=context,
                    backend=args.backend,
                )
                result = run_benchmark_suite(
                    "cli",
                    (case,),
                    warmups=args.warmups,
                    iterations=args.iterations,
                )
                if args.output:
                    Path(args.output).write_text(
                        json.dumps(result.model_dump(mode="json", exclude_none=True), indent=2),
                        encoding="utf-8",
                    )
                _dump(result)
                return
            kwargs = {
                "policy_stack": policy_stack,
                "exceptions": exceptions,
                "context": context,
            }
            if args.command == "evaluate":
                result = evaluate_program(_load(args.program), evidence, policies, **kwargs)
            elif args.command == "solve":
                result = solve_program(
                    _load(args.program), evidence, policies, backend=args.backend, **kwargs
                )
            elif args.command == "audit":
                result = run_audit(
                    _load(args.program), evidence, policies, backend=args.backend, **kwargs
                )
                if args.certificate_output and result.certificate is not None:
                    Path(args.certificate_output).write_text(
                        json.dumps(
                            result.certificate.model_dump(mode="json", exclude_none=True),
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
            else:
                result = compare_program(
                    _load(args.program),
                    evidence,
                    policies,
                    backends=tuple(SolverBackendName(value) for value in args.backends),
                    **kwargs,
                )
    _dump(result)


if __name__ == "__main__":
    main()
