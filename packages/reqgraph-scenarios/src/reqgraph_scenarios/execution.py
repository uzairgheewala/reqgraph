from __future__ import annotations

from reqgraph.audit import run_audit
from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, Severity
from reqgraph.solvers.service import solve_program
from reqgraph_scenarios.coverage import classify_scenario
from reqgraph_scenarios.materialize import materialize_scenario
from reqgraph_scenarios.models import (
    ExpectationFinding,
    OracleKind,
    OracleResult,
    QueryKind,
    ScenarioExecution,
    ScenarioRunStatus,
    ScenarioSpec,
)


def _assignments(run) -> set[tuple[str, str]]:
    if run is None or run.solution_set.primary is None:
        return set()
    aliases: dict[str, set[str]] = {}
    for item in run.problem.eligibility_graph.evidence:
        aliases[item.canonical_id] = {item.canonical_id, *item.selected_attempt_ids}
    selected: set[tuple[str, str]] = set()
    for assignment in run.solution_set.primary.assignments:
        for evidence_id in aliases.get(assignment.evidence_id, {assignment.evidence_id}):
            selected.add((evidence_id, assignment.requirement_id))
    return selected


def execute_scenario(scenario: ScenarioSpec) -> ScenarioExecution:
    materialized = materialize_scenario(scenario)
    world = materialized.world
    diagnostics: list[Diagnostic] = list(materialized.diagnostics)
    runs = []
    explanation_codes: set[str] = set()

    for profile in scenario.execution_profiles:
        if scenario.query.kind == QueryKind.AUDIT:
            audit = run_audit(
                world.program,
                world.evidence,
                world.policies,
                policy_stack=world.policy_stack,
                exceptions=world.exceptions,
                context=world.context,
                backend=profile.backend,
                objective=profile.objective,
                limits=profile.limits,
            )
            diagnostics.extend(audit.diagnostics)
            if audit.allocation_run is not None:
                runs.append(audit.allocation_run)
            if audit.explanation_graph is not None:
                explanation_codes.update(item.code for item in audit.explanation_graph.facts)
        else:
            result = solve_program(
                world.program,
                world.evidence,
                world.policies,
                backend=profile.backend,
                objective=profile.objective,
                limits=profile.limits,
                policy_stack=world.policy_stack,
                exceptions=world.exceptions,
                context=world.context,
            )
            diagnostics.extend(result.diagnostics)
            if result.run is not None:
                runs.append(result.run)

    oracle_runs = list(runs)
    authoritative_run = next(
        (
            run
            for run in oracle_runs
            if run.backend_selected == scenario.oracle.authoritative_backend
        ),
        None,
    )
    if OracleKind.EXHAUSTIVE in scenario.oracle.kinds and authoritative_run is None:
        result = solve_program(
            world.program,
            world.evidence,
            world.policies,
            backend=scenario.oracle.authoritative_backend,
            policy_stack=world.policy_stack,
            exceptions=world.exceptions,
            context=world.context,
        )
        diagnostics.extend(result.diagnostics)
        if result.run is not None:
            authoritative_run = result.run
            oracle_runs.append(result.run)

    findings: list[ExpectationFinding] = []
    primary_run = authoritative_run or next(
        (run for run in oracle_runs if run.solution_set.primary is not None),
        None,
    )
    primary = primary_run.solution_set.primary if primary_run is not None else None

    allowed = scenario.expectations.allowed_root_statuses
    if allowed:
        actual_status = primary.root_outcome.status if primary is not None else None
        findings.append(
            ExpectationFinding(
                code="EXPECT_ROOT_STATUS",
                passed=actual_status in allowed,
                message=(
                    f"Root status {actual_status.value if actual_status else 'missing'} "
                    f"must be one of {sorted(item.value for item in allowed)}."
                ),
                details={
                    "actual": actual_status.value if actual_status else None,
                    "allowed": sorted(item.value for item in allowed),
                },
            )
        )

    selected = _assignments(primary_run)
    for assignment in scenario.expectations.required_assignments:
        findings.append(
            ExpectationFinding(
                code="EXPECT_REQUIRED_ASSIGNMENT",
                passed=assignment.key in selected,
                message=f"Required assignment {assignment.key} must be present.",
                details={"assignment": list(assignment.key)},
            )
        )
    for assignment in scenario.expectations.forbidden_assignments:
        findings.append(
            ExpectationFinding(
                code="EXPECT_FORBIDDEN_ASSIGNMENT",
                passed=assignment.key not in selected,
                message=f"Forbidden assignment {assignment.key} must be absent.",
                details={"assignment": list(assignment.key)},
            )
        )
    if scenario.expectations.require_valid_solution:
        valid = primary_run is not None and primary_run.validation is not None and primary_run.validation.valid
        findings.append(
            ExpectationFinding(
                code="EXPECT_VALID_SOLUTION",
                passed=bool(valid),
                message="The authoritative solution must pass independent validation.",
            )
        )
    if scenario.expectations.require_optimal:
        optimal = primary is not None and primary.is_optimal
        findings.append(
            ExpectationFinding(
                code="EXPECT_OPTIMAL_SOLUTION",
                passed=bool(optimal),
                message="The authoritative solution must be proven optimal.",
            )
        )

    diagnostic_codes = {item.code for item in diagnostics}
    for code in scenario.expectations.required_diagnostic_codes:
        findings.append(
            ExpectationFinding(
                code="EXPECT_DIAGNOSTIC",
                passed=code in diagnostic_codes,
                message=f"Diagnostic {code} must be emitted.",
                details={"required_code": code},
            )
        )
    for code in scenario.expectations.required_explanation_codes:
        findings.append(
            ExpectationFinding(
                code="EXPECT_EXPLANATION",
                passed=code in explanation_codes,
                message=f"Explanation fact {code} must be emitted.",
                details={"required_code": code},
            )
        )

    divergences: list[dict[str, object]] = []
    comparable = [
        run for run in oracle_runs
        if run.solution_set.primary is not None
        and (run.validation is None or run.validation.valid)
    ]
    if len(comparable) > 1:
        statuses = {
            run.backend_selected.value: run.solution_set.primary.root_outcome.status.value
            for run in comparable
        }
        objectives = {
            run.backend_selected.value: run.solution_set.primary.objective.as_tuple()
            for run in comparable
        }
        assignments = {
            run.backend_selected.value: run.solution_set.primary.canonical_key
            for run in comparable
        }
        if len(set(statuses.values())) > 1:
            divergences.append({"code": "STATUS_DIVERGENCE", "values": statuses})
        if len(set(objectives.values())) > 1:
            divergences.append({"code": "OBJECTIVE_DIVERGENCE", "values": objectives})
        if len(set(assignments.values())) > 1:
            divergences.append({"code": "ASSIGNMENT_DIVERGENCE", "values": assignments})
    divergence_codes = {str(item.get("code")) for item in divergences}
    if scenario.expectations.require_backend_agreement:
        findings.append(
            ExpectationFinding(
                code="EXPECT_BACKEND_AGREEMENT",
                passed=not divergences,
                message="Compared backends must agree semantically.",
                details={"divergences": divergences},
            )
        )
    for code in scenario.expectations.required_divergence_codes:
        findings.append(
            ExpectationFinding(
                code="EXPECT_REQUIRED_DIVERGENCE",
                passed=code in divergence_codes,
                message=f"Differential execution must emit {code}.",
                details={"required_code": code, "actual_codes": sorted(divergence_codes)},
            )
        )
    for code in scenario.expectations.forbidden_divergence_codes:
        findings.append(
            ExpectationFinding(
                code="EXPECT_FORBIDDEN_DIVERGENCE",
                passed=code not in divergence_codes,
                message=f"Differential execution must not emit {code}.",
                details={"forbidden_code": code, "actual_codes": sorted(divergence_codes)},
            )
        )

    if not findings:
        findings.append(
            ExpectationFinding(
                code="EXPECT_EXECUTION_COMPLETED",
                passed=primary_run is not None,
                message="At least one execution profile must produce an allocation run.",
            )
        )
    oracle_passed = all(item.passed for item in findings)
    oracle = OracleResult(
        kinds=scenario.oracle.kinds,
        passed=oracle_passed,
        findings=tuple(findings),
        authoritative_run=authoritative_run,
        differential_divergences=tuple(divergences),
    )
    has_errors = any(item.severity == Severity.ERROR for item in diagnostics)
    if oracle_passed:
        status = ScenarioRunStatus.PASSED
    elif primary_run is None and has_errors:
        status = ScenarioRunStatus.INVALID
    elif primary_run is None:
        status = ScenarioRunStatus.UNSUPPORTED
    else:
        status = ScenarioRunStatus.FAILED
    coverage = classify_scenario(scenario)
    fingerprint = semantic_fingerprint(
        {
            "scenario": scenario,
            "materialized": materialized.semantic_fingerprint,
            "runs": [run.semantic_fingerprint for run in oracle_runs],
            "oracle": oracle,
            "coverage": coverage,
            "status": status,
        }
    )
    return ScenarioExecution(
        scenario=scenario,
        materialized=materialized,
        runs=tuple(oracle_runs),
        oracle=oracle,
        coverage=coverage,
        status=status,
        diagnostics=tuple(diagnostics),
        semantic_fingerprint=fingerprint,
    )
