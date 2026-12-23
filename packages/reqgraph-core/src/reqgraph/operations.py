"""Native execution handlers shared by embedded and standalone workers."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel

from reqgraph.allocation import ObjectiveProfile, SolveLimits, SolverBackendName
from reqgraph.audit import run_audit
from reqgraph.compiler import compile_program
from reqgraph.evaluation import evaluate_program
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.exceptions import ExceptionSetVersion
from reqgraph.policies import AcademicPolicySet, PolicyStack
from reqgraph.runtime import ExecutionHandler, ProgressCallback
from reqgraph.solvers.service import solve_program
from reqgraph.telemetry import CancellationToken, TraceRecorder
from reqgraph.temporal import TemporalContext


def _context(payload: dict[str, Any]) -> TemporalContext:
    value = payload.get("context") or {}
    if payload.get("as_of") and "as_of" not in value:
        value = {**value, "as_of": payload["as_of"]}
    if isinstance(value.get("as_of"), str):
        value = {**value, "as_of": date.fromisoformat(value["as_of"])}
    return TemporalContext.model_validate(value)


def _handler(kind: str) -> ExecutionHandler:
    def execute(
        payload: dict[str, Any],
        token: CancellationToken,
        trace: TraceRecorder,
        progress: ProgressCallback,
    ) -> BaseModel:
        progress(0.05, "Validating inputs.")
        program = payload["program"]
        result: BaseModel
        if kind == "compile":
            with trace.span("compile.base"):
                result = compile_program(program)
        else:
            evidence = EvidenceSnapshot.model_validate(payload["evidence"])
            policies = AcademicPolicySet.model_validate(payload.get("policies", {}))
            stack = (
                PolicyStack.model_validate(payload["policy_stack"])
                if payload.get("policy_stack")
                else None
            )
            exceptions = (
                ExceptionSetVersion.model_validate(payload["exceptions"])
                if payload.get("exceptions")
                else None
            )
            context = _context(payload)
            progress(0.15, "Executing operation.")
            if kind == "evaluate":
                with trace.span("evaluate"):
                    result = evaluate_program(
                        program,
                        evidence,
                        policies,
                        policy_stack=stack,
                        exceptions=exceptions,
                        context=context,
                    )
            else:
                backend = SolverBackendName(payload.get("backend", "auto"))
                objective = ObjectiveProfile.model_validate(payload.get("objective", {}))
                limits = SolveLimits.model_validate(payload.get("limits", {}))
                if kind == "allocation":
                    with trace.span("solver.solve"):
                        result = solve_program(
                            program,
                            evidence,
                            policies,
                            backend,
                            objective,
                            limits,
                            policy_stack=stack,
                            exceptions=exceptions,
                            context=context,
                        )
                else:
                    result = run_audit(
                        program,
                        evidence,
                        policies,
                        policy_stack=stack,
                        exceptions=exceptions,
                        context=context,
                        backend=backend,
                        objective=objective,
                        limits=limits,
                        trace=trace,
                        cancellation=token,
                    )
        token.raise_if_cancelled()
        progress(0.95, "Persisting artifacts.")
        return result

    return execute


def native_handlers() -> dict[str, ExecutionHandler]:
    return {kind: _handler(kind) for kind in ("compile", "evaluate", "allocation", "audit")}
