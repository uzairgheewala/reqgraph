from __future__ import annotations

from collections import Counter
from typing import Literal

from reqgraph.allocation import (
    AllocationProblem,
    AllocationRun,
    ObjectiveProfile,
    SolutionSet,
    SolveLimits,
    SolveStatus,
    SolverBackendName,
    SolverComparison,
    SolverDivergence,
    build_allocation_problem,
    validate_solution,
)
from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, FrozenModel, Severity
from reqgraph.compiler import CompilationArtifact, compile_program
from reqgraph.eligibility import EligibilityGraph, build_eligibility_graph
from reqgraph.evidence import EvidencePolicySet, EvidenceSnapshot
from reqgraph.exceptions import ExceptionOverlayArtifact, ExceptionSetVersion, apply_exception_set
from reqgraph.policies import PolicyResolution, PolicyStack, resolve_policy_stack
from reqgraph.temporal import TemporalContext, effective_interval_diagnostic
from reqgraph.outcomes import OutcomeStatus
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.solvers.cp_sat import CpSatBackend
from reqgraph.solvers.exhaustive import ExhaustiveBackend
from reqgraph.solvers.greedy import GreedyBackend
from reqgraph.solvers.matching import MatchingBackend


class ProgramSolveResult(FrozenModel):
    schema_version: Literal["program-solve-result.v1"] = "program-solve-result.v1"
    status: OutcomeStatus
    compilation: CompilationArtifact
    effective_compilation: CompilationArtifact | None = None
    policy_resolution: PolicyResolution | None = None
    exception_overlay: ExceptionOverlayArtifact | None = None
    eligibility_graph: EligibilityGraph | None = None
    run: AllocationRun | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str | None = None


class ProgramSolverComparison(FrozenModel):
    schema_version: Literal["program-solver-comparison.v1"] = "program-solver-comparison.v1"
    compilation: CompilationArtifact
    effective_compilation: CompilationArtifact | None = None
    policy_resolution: PolicyResolution | None = None
    exception_overlay: ExceptionOverlayArtifact | None = None
    eligibility_graph: EligibilityGraph | None = None
    comparison: SolverComparison | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str | None = None


_BACKENDS = {
    SolverBackendName.GREEDY: GreedyBackend(),
    SolverBackendName.EXHAUSTIVE: ExhaustiveBackend(),
    SolverBackendName.MATCHING: MatchingBackend(),
    SolverBackendName.CP_SAT: CpSatBackend(),
}


def backend_support(problem: AllocationProblem):
    return {
        name.value: backend.supports(problem)
        for name, backend in _BACKENDS.items()
    }


def _select_auto(problem: AllocationProblem, limits: SolveLimits) -> SolverBackendName | None:
    matching = _BACKENDS[SolverBackendName.MATCHING]
    if matching.supports(problem).supported:
        return SolverBackendName.MATCHING
    cp_sat = _BACKENDS[SolverBackendName.CP_SAT]
    if cp_sat.supports(problem).supported:
        return SolverBackendName.CP_SAT
    if problem.estimated_state_count <= limits.max_states:
        return SolverBackendName.EXHAUSTIVE
    return None


def solve_allocation(
    problem: AllocationProblem,
    backend: SolverBackendName | str = SolverBackendName.AUTO,
    objective: ObjectiveProfile | None = None,
    limits: SolveLimits | None = None,
) -> AllocationRun:
    requested = SolverBackendName(backend)
    objective = objective or ObjectiveProfile()
    limits = limits or SolveLimits()
    diagnostics: list[Diagnostic] = []

    selected = requested
    if requested == SolverBackendName.AUTO:
        selected_backend = _select_auto(problem, limits)
        if selected_backend is None:
            support = _BACKENDS[SolverBackendName.CP_SAT].supports(problem)
            solution_set = SolutionSet(
                backend=SolverBackendName.AUTO,
                solve_status=SolveStatus.UNSUPPORTED,
                support=support.model_copy(update={"backend": SolverBackendName.AUTO}),
                diagnostics=(
                    Diagnostic(
                        code="SOL-E100",
                        severity=Severity.ERROR,
                        message=(
                            "Automatic selection found no authoritative backend: CP-SAT is unavailable "
                            "and the exhaustive state estimate exceeds the configured bound."
                        ),
                        details={
                            "estimated_state_count": problem.estimated_state_count,
                            "max_states": limits.max_states,
                        },
                    ),
                ),
            )
            payload = {
                "requested": requested,
                "selected": requested,
                "problem": problem.semantic_fingerprint,
                "solution_set": solution_set,
            }
            return AllocationRun(
                backend_requested=requested,
                backend_selected=requested,
                problem=problem,
                solution_set=solution_set,
                diagnostics=solution_set.diagnostics,
                semantic_fingerprint=semantic_fingerprint(payload),
            )
        selected = selected_backend
        diagnostics.append(
            Diagnostic(
                code="SOL-I001",
                severity=Severity.INFO,
                message=f"Automatic backend selection chose {selected.value}.",
                details={"topology": problem.topology.value},
            )
        )

    solution_set = _BACKENDS[selected].solve(problem, objective, limits)
    validation = None
    if solution_set.primary is not None:
        validation = validate_solution(problem, solution_set.primary, objective)
        if not validation.valid:
            diagnostics.append(
                Diagnostic(
                    code="SOL-E101",
                    severity=Severity.ERROR,
                    message="The selected backend produced a solution that failed independent validation.",
                    details={"backend": selected.value},
                )
            )
    diagnostics.extend(solution_set.diagnostics)
    if validation is not None:
        diagnostics.extend(validation.diagnostics)

    payload = {
        "requested": requested,
        "selected": selected,
        "problem": problem.semantic_fingerprint,
        "solution_set": solution_set,
        "validation": validation,
    }
    return AllocationRun(
        backend_requested=requested,
        backend_selected=selected,
        problem=problem,
        solution_set=solution_set,
        validation=validation,
        diagnostics=tuple(diagnostics),
        semantic_fingerprint=semantic_fingerprint(payload),
    )


def solve_program(
    program: RequirementProgramVersion | dict,
    snapshot: EvidenceSnapshot,
    policies: EvidencePolicySet | None = None,
    backend: SolverBackendName | str = SolverBackendName.AUTO,
    objective: ObjectiveProfile | None = None,
    limits: SolveLimits | None = None,
    *,
    policy_stack: PolicyStack | None = None,
    exceptions: ExceptionSetVersion | None = None,
    context: TemporalContext | None = None,
) -> ProgramSolveResult:
    context = context or TemporalContext()
    compilation = compile_program(program)
    if compilation.normalized_program is None:
        return ProgramSolveResult(
            status=OutcomeStatus.INVALID_PROGRAM,
            compilation=compilation,
            diagnostics=compilation.diagnostics,
        )
    applicability = effective_interval_diagnostic(
        compilation.normalized_program.effective_interval, context,
        code="VER-E003", entity_type="Requirement program version",
        entity_id=f"{compilation.normalized_program.program_id}:{compilation.normalized_program.version}",
    )
    if applicability is not None:
        return ProgramSolveResult(
            status=OutcomeStatus.INVALID_PROGRAM,
            compilation=compilation,
            diagnostics=(*compilation.diagnostics, applicability),
        )
    policy_resolution = resolve_policy_stack(
        policy_stack,
        context,
        policies or EvidencePolicySet(),
    )
    overlay = apply_exception_set(
        compilation.normalized_program,
        snapshot,
        exceptions,
        context,
    )
    effective_compilation = compile_program(overlay.effective_program)
    if effective_compilation.normalized_program is None:
        diagnostics = (
            *compilation.diagnostics,
            *policy_resolution.diagnostics,
            *overlay.diagnostics,
            *effective_compilation.diagnostics,
        )
        return ProgramSolveResult(
            status=OutcomeStatus.INVALID_PROGRAM,
            compilation=compilation,
            effective_compilation=effective_compilation,
            policy_resolution=policy_resolution,
            exception_overlay=overlay,
            diagnostics=diagnostics,
        )
    effective_policies = policy_resolution.effective_policy
    graph = build_eligibility_graph(
        effective_compilation.normalized_program,
        overlay.effective_evidence,
        effective_policies,
        overlay,
        context,
    )
    problem = build_allocation_problem(
        effective_compilation.normalized_program,
        graph,
        overlay,
    )
    run = solve_allocation(problem, backend, objective, limits)
    status = (
        run.solution_set.primary.root_outcome.status
        if run.solution_set.primary is not None
        and (run.validation is None or run.validation.valid)
        else OutcomeStatus.INDETERMINATE
    )
    diagnostics = (
        *compilation.diagnostics,
        *effective_compilation.diagnostics,
        *policy_resolution.diagnostics,
        *overlay.diagnostics,
        *graph.diagnostics,
        *run.diagnostics,
    )
    return ProgramSolveResult(
        status=status,
        compilation=compilation,
        effective_compilation=effective_compilation,
        policy_resolution=policy_resolution,
        exception_overlay=overlay,
        eligibility_graph=graph,
        run=run,
        diagnostics=diagnostics,
        semantic_fingerprint=semantic_fingerprint(
            {
                "compilation": effective_compilation.semantic_fingerprint,
                "evidence": overlay.effective_evidence,
                "policies": policy_resolution.semantic_fingerprint,
                "exceptions": overlay.semantic_fingerprint,
                "context": context,
                "run": run.semantic_fingerprint,
            }
        ),
    )


def compare_backends(
    problem: AllocationProblem,
    backends: tuple[SolverBackendName, ...] = (
        SolverBackendName.GREEDY,
        SolverBackendName.EXHAUSTIVE,
        SolverBackendName.MATCHING,
        SolverBackendName.CP_SAT,
    ),
    objective: ObjectiveProfile | None = None,
    limits: SolveLimits | None = None,
) -> SolverComparison:
    objective = objective or ObjectiveProfile()
    limits = limits or SolveLimits()
    runs = tuple(
        solve_allocation(problem, backend, objective, limits)
        for backend in backends
    )
    valid_runs = [
        run
        for run in runs
        if run.solution_set.primary is not None
        and (run.validation is None or run.validation.valid)
    ]
    divergences: list[SolverDivergence] = []
    statuses = {
        run.backend_selected: run.solution_set.primary.root_outcome.status
        for run in valid_runs
    }
    objectives = {
        run.backend_selected: run.solution_set.primary.objective.as_tuple()
        for run in valid_runs
    }
    assignments = {
        run.backend_selected: run.solution_set.primary.canonical_key
        for run in valid_runs
    }
    if len(set(statuses.values())) > 1:
        divergences.append(
            SolverDivergence(
                code="SOLVER_STATUS_DIVERGENCE",
                message="Backends produced different root requirement statuses.",
                backends=tuple(statuses),
                details={name.value: value.value for name, value in statuses.items()},
            )
        )
    if len(set(objectives.values())) > 1:
        divergences.append(
            SolverDivergence(
                code="SOLVER_OBJECTIVE_DIVERGENCE",
                message="Backends produced different semantic objective vectors.",
                backends=tuple(objectives),
                details={name.value: list(value) for name, value in objectives.items()},
            )
        )
    if len(set(assignments.values())) > 1:
        divergences.append(
            SolverDivergence(
                code="SOLVER_ASSIGNMENT_VARIATION",
                message="Backends selected different assignment sets.",
                backends=tuple(assignments),
                details={name.value: list(value) for name, value in assignments.items()},
            )
        )

    authoritative_statuses = [
        run.solution_set.primary.root_outcome.status
        for run in valid_runs
        if run.solution_set.primary.is_optimal
    ]
    consensus = None
    if authoritative_statuses:
        counts = Counter(authoritative_statuses)
        consensus = counts.most_common(1)[0][0]
        if len(counts) > 1:
            divergences.append(
                SolverDivergence(
                    code="AUTHORITATIVE_DISAGREEMENT",
                    message="Backends claiming optimality disagree on the root status.",
                    backends=tuple(
                        run.backend_selected
                        for run in valid_runs
                        if run.solution_set.primary.is_optimal
                    ),
                )
            )

    payload = {
        "runs": [run.semantic_fingerprint for run in runs],
        "divergences": divergences,
        "consensus": consensus,
    }
    return SolverComparison(
        runs=runs,
        divergences=tuple(divergences),
        consensus_status=consensus,
        semantic_fingerprint=semantic_fingerprint(payload),
    )


def compare_program(
    program: RequirementProgramVersion | dict,
    snapshot: EvidenceSnapshot,
    policies: EvidencePolicySet | None = None,
    backends: tuple[SolverBackendName, ...] = (
        SolverBackendName.GREEDY,
        SolverBackendName.EXHAUSTIVE,
        SolverBackendName.MATCHING,
        SolverBackendName.CP_SAT,
    ),
    objective: ObjectiveProfile | None = None,
    limits: SolveLimits | None = None,
    *,
    policy_stack: PolicyStack | None = None,
    exceptions: ExceptionSetVersion | None = None,
    context: TemporalContext | None = None,
) -> ProgramSolverComparison:
    context = context or TemporalContext()
    compilation = compile_program(program)
    if compilation.normalized_program is None:
        return ProgramSolverComparison(
            compilation=compilation,
            diagnostics=compilation.diagnostics,
        )
    applicability = effective_interval_diagnostic(
        compilation.normalized_program.effective_interval, context,
        code="VER-E003", entity_type="Requirement program version",
        entity_id=f"{compilation.normalized_program.program_id}:{compilation.normalized_program.version}",
    )
    if applicability is not None:
        return ProgramSolverComparison(
            compilation=compilation,
            diagnostics=(*compilation.diagnostics, applicability),
        )
    policy_resolution = resolve_policy_stack(
        policy_stack,
        context,
        policies or EvidencePolicySet(),
    )
    overlay = apply_exception_set(
        compilation.normalized_program,
        snapshot,
        exceptions,
        context,
    )
    effective_compilation = compile_program(overlay.effective_program)
    if effective_compilation.normalized_program is None:
        diagnostics = (
            *compilation.diagnostics,
            *policy_resolution.diagnostics,
            *overlay.diagnostics,
            *effective_compilation.diagnostics,
        )
        return ProgramSolverComparison(
            compilation=compilation,
            effective_compilation=effective_compilation,
            policy_resolution=policy_resolution,
            exception_overlay=overlay,
            diagnostics=diagnostics,
        )
    graph = build_eligibility_graph(
        effective_compilation.normalized_program,
        overlay.effective_evidence,
        policy_resolution.effective_policy,
        overlay,
        context,
    )
    problem = build_allocation_problem(
        effective_compilation.normalized_program,
        graph,
        overlay,
    )
    comparison = compare_backends(problem, backends, objective, limits)
    diagnostics = (
        *compilation.diagnostics,
        *effective_compilation.diagnostics,
        *policy_resolution.diagnostics,
        *overlay.diagnostics,
        *graph.diagnostics,
        *(
            diagnostic
            for run in comparison.runs
            for diagnostic in run.diagnostics
        ),
    )
    return ProgramSolverComparison(
        compilation=compilation,
        effective_compilation=effective_compilation,
        policy_resolution=policy_resolution,
        exception_overlay=overlay,
        eligibility_graph=graph,
        comparison=comparison,
        diagnostics=diagnostics,
        semantic_fingerprint=semantic_fingerprint(
            {
                "compilation": effective_compilation.semantic_fingerprint,
                "evidence": overlay.effective_evidence,
                "policies": policy_resolution.semantic_fingerprint,
                "exceptions": overlay.semantic_fingerprint,
                "context": context,
                "comparison": comparison.semantic_fingerprint,
            }
        ),
    )

