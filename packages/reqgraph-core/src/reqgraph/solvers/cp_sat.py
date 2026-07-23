from __future__ import annotations

from collections import defaultdict
from time import perf_counter

from reqgraph.aggregates import measure_aggregate
from reqgraph.allocation import (
    AllocationProblem,
    Assignment,
    ObjectiveProfile,
    SolutionSet,
    SolveLimits,
    SolveStatus,
    SolverBackendName,
    SolverStats,
    SupportAssessment,
    make_solution,
)
from reqgraph.common import Diagnostic, Severity
from reqgraph.eligibility import EligibilityState
from reqgraph.policies import OverlapMode
from reqgraph.requirements import (
    AllOfNode,
    AnyOfNode,
    AtLeastNode,
    AtMostNode,
    CreditMinimumNode,
    DistinctCountNode,
    GpaMinimumNode,
    ExactlyNode,
    RequirementNode,
)


def _ortools_available() -> bool:
    try:
        from ortools.sat.python import cp_model  # noqa: F401
    except ImportError:
        return False
    return True


def _walk(node: RequirementNode):
    yield node
    for child in getattr(node, "children", ()):
        yield from _walk(child)


class CpSatBackend:
    name = SolverBackendName.CP_SAT

    def supports(self, problem: AllocationProblem) -> SupportAssessment:
        reasons: list[str] = []
        if not _ortools_available():
            reasons.append("Optional dependency 'ortools' is not installed.")
        if any(
            edge.state == EligibilityState.UNKNOWN
            for edge in problem.eligibility_graph.edges
        ):
            reasons.append(
                "CP-SAT v1 declines unknown eligibility because indeterminate-state "
                "optimization is not yet encoded."
            )
        return SupportAssessment(
            supported=not reasons,
            backend=self.name,
            reasons=tuple(reasons),
            capability_region=(
                "General finite requirement composition, scope-local capacity, cross-scope "
                "overlap, forced assignments, waivers, credit/GPA/distinct aggregates, exact "
                "lexicographic objective optimization, and deterministic canonical tie-breaking "
                "for fully known eligibility graphs."
            ),
        )

    def solve(
        self,
        problem: AllocationProblem,
        objective: ObjectiveProfile,
        limits: SolveLimits,
    ) -> SolutionSet:
        support = self.supports(problem)
        if not support.supported:
            return SolutionSet(
                backend=self.name,
                solve_status=SolveStatus.UNSUPPORTED,
                support=support,
                diagnostics=(
                    Diagnostic(
                        code="CPS-E001",
                        severity=Severity.ERROR,
                        message="CP-SAT backend is unavailable for this problem.",
                        details={"reasons": list(support.reasons)},
                    ),
                ),
            )

        from ortools.sat.python import cp_model

        started = perf_counter()
        model = cp_model.CpModel()
        demand_map = problem.demand_map()
        evidence_map = problem.evidence_map()
        assignment_vars: dict[tuple[str, str], object] = {}
        by_resource: dict[tuple[str, str, str], list] = defaultdict(list)
        by_requirement: dict[str, list] = defaultdict(list)

        for demand in problem.leaf_demands:
            for evidence_id in demand.candidate_evidence_ids:
                variable = model.new_bool_var(
                    f"x__{evidence_id.replace(':', '_')}__{demand.requirement_id.replace(':', '_')}"
                )
                assignment_vars[(evidence_id, demand.requirement_id)] = variable
                by_resource[(evidence_id, demand.scope_id, demand.consumption_dimension)].append(variable)
                by_requirement[demand.requirement_id].append(variable)

        for variables in by_resource.values():
            model.add(sum(variables) <= 1)
        for demand in problem.leaf_demands:
            variables = by_requirement[demand.requirement_id]
            model.add(sum(variables) <= demand.demand)
            if demand.distinct_by in {"course", "subject"}:
                by_distinct: dict[str, list] = defaultdict(list)
                for evidence_id in demand.candidate_evidence_ids:
                    item = evidence_map[evidence_id]
                    if demand.distinct_by == "course":
                        value = item.course_id
                    else:
                        course = problem.program.course_map().get(item.course_id)
                        value = (
                            course.subject
                            if course is not None and course.subject
                            else item.course_id.split(":")[-2]
                            if ":" in item.course_id
                            else item.course_id
                        )
                    by_distinct[value].append(
                        assignment_vars[(evidence_id, demand.requirement_id)]
                    )
                for distinct_variables in by_distinct.values():
                    model.add(sum(distinct_variables) <= 1)

        for forced in problem.forced_assignments:
            variable = assignment_vars.get(forced.key)
            if variable is not None:
                model.add(variable == 1)

        overlap_penalty_terms = []
        demand_map_local = problem.demand_map()
        for rule in problem.overlap_rules:
            shared_variables = []
            for evidence_id in evidence_map:
                left_variables = [
                    variable
                    for (candidate_id, requirement_id), variable in assignment_vars.items()
                    if candidate_id == evidence_id
                    and demand_map_local[requirement_id].scope_id == rule.left_scope_id
                    and demand_map_local[requirement_id].consumption_dimension == rule.consumption_dimension
                ]
                right_variables = [
                    variable
                    for (candidate_id, requirement_id), variable in assignment_vars.items()
                    if candidate_id == evidence_id
                    and demand_map_local[requirement_id].scope_id == rule.right_scope_id
                    and demand_map_local[requirement_id].consumption_dimension == rule.consumption_dimension
                ]
                if not left_variables or not right_variables:
                    continue
                left_used = model.new_bool_var(f"left_used__{rule.rule_id}__{evidence_id}")
                right_used = model.new_bool_var(f"right_used__{rule.rule_id}__{evidence_id}")
                model.add(left_used == sum(left_variables))
                model.add(right_used == sum(right_variables))
                shared = model.new_bool_var(f"shared__{rule.rule_id}__{evidence_id}")
                model.add(shared <= left_used)
                model.add(shared <= right_used)
                model.add(shared >= left_used + right_used - 1)
                permitted = any(
                    (
                        tuple(sorted((permission.left_scope_id, permission.right_scope_id)))
                        == tuple(sorted((rule.left_scope_id, rule.right_scope_id)))
                    )
                    and (
                        permission.evidence_id in {evidence_id, *evidence_map[evidence_id].selected_attempt_ids}
                        if permission.evidence_id is not None
                        else permission.course_id == evidence_map[evidence_id].course_id
                        if permission.course_id is not None
                        else True
                    )
                    for permission in problem.sharing_permissions
                )
                if not permitted:
                    shared_variables.append(shared)
                if rule.mode == OverlapMode.DISCOURAGED:
                    overlap_penalty_terms.append(rule.penalty_per_shared * shared)
            if rule.mode in {OverlapMode.PROHIBITED, OverlapMode.BOUNDED}:
                limit = 0 if rule.mode == OverlapMode.PROHIBITED else rule.max_shared
                model.add(sum(shared_variables) <= limit)

        edge_map: dict[str, list] = defaultdict(list)
        for edge in problem.eligibility_graph.edges:
            edge_map[edge.requirement_id].append(edge)

        def threshold_bool(variables, threshold: int, name: str):
            count = model.new_int_var(0, len(variables), f"count__{name}")
            model.add(count == sum(variables))
            result = model.new_bool_var(f"sat__{name}")
            rows = [
                (value, int(value >= threshold))
                for value in range(len(variables) + 1)
            ]
            model.add_allowed_assignments([count, result], rows)
            return result

        def fixed_bool(value: bool, name: str):
            result = model.new_bool_var(f"fixed__{name}")
            model.add(result == int(value))
            return result

        completed_vars: dict[str, object] = {}
        any_vars: dict[str, object] = {}

        def build_node(node: RequirementNode, completed_only: bool):
            cache = completed_vars if completed_only else any_vars
            if node.node_id in cache:
                return cache[node.node_id]
            children = getattr(node, "children", None)
            suffix = "completed" if completed_only else "any"
            if children is None:
                if node.node_id in problem.eligibility_graph.waived_requirement_ids:
                    result = fixed_bool(True, f"{node.node_id}__{suffix}__waived")
                elif isinstance(node, (CreditMinimumNode, GpaMinimumNode, DistinctCountNode)):
                    measurement = measure_aggregate(node, problem.eligibility_graph)
                    value = (
                        measurement.completed_amount
                        if completed_only
                        else measurement.total_amount
                    )
                    enough = value >= measurement.required_amount
                    if isinstance(node, GpaMinimumNode):
                        credits_key = (
                            "completed_graded_credits"
                            if completed_only
                            else "total_graded_credits"
                        )
                        enough = enough and float(measurement.metadata.get(credits_key, 0) or 0) >= node.minimum_graded_credits
                    result = fixed_bool(enough, f"{node.node_id}__{suffix}")
                else:
                    demand = demand_map[node.node_id]
                    variables = []
                    for evidence_id in demand.candidate_evidence_ids:
                        if (
                            completed_only
                            and evidence_map[evidence_id].status.value != "completed"
                        ):
                            continue
                        variables.append(
                            assignment_vars[(evidence_id, node.node_id)]
                        )
                    result = threshold_bool(
                        variables,
                        demand.demand,
                        f"{node.node_id}__{suffix}",
                    )
                cache[node.node_id] = result
                return result

            child_variables = [build_node(child, completed_only) for child in children]
            count = model.new_int_var(
                0,
                len(child_variables),
                f"child_count__{node.node_id}__{suffix}",
            )
            model.add(count == sum(child_variables))
            result = model.new_bool_var(f"node_sat__{node.node_id}__{suffix}")
            if isinstance(node, AllOfNode):
                predicate = lambda value: value == len(child_variables)
            elif isinstance(node, AnyOfNode):
                predicate = lambda value: value >= 1
            elif isinstance(node, AtLeastNode):
                predicate = lambda value: value >= node.count
            elif isinstance(node, AtMostNode):
                predicate = lambda value: value <= node.count
            elif isinstance(node, ExactlyNode):
                predicate = lambda value: value == node.count
            else:
                predicate = lambda value: False
            rows = [
                (value, int(predicate(value)))
                for value in range(len(child_variables) + 1)
            ]
            model.add_allowed_assignments([count, result], rows)
            cache[node.node_id] = result
            return result

        nodes = tuple(_walk(problem.program.root))
        root_completed = build_node(problem.program.root, True)
        root_any = build_node(problem.program.root, False)
        completed_count = sum(completed_vars[node.node_id] for node in nodes)
        any_count = sum(any_vars[node.node_id] for node in nodes)
        provisional_count = any_count - completed_count

        # For fully known eligibility, root status is UNSATISFIED, PROVISIONAL,
        # or SATISFIED. This expression exactly reproduces status_rank().
        root_rank = 1 + root_completed + 2 * root_any
        progress_score = sum(
            node.priority_weight
            * (completed_vars[node.node_id] + 3 * any_vars[node.node_id])
            for node in nodes
        )
        flexibility_cost = sum(
            max(0, problem.evidence_flexibility.get(evidence_id, 1) - 1)
            * variable
            for (evidence_id, _), variable in assignment_vars.items()
        )
        assignment_count = sum(assignment_vars.values())

        exception_usage_vars = []
        exception_to_vars: dict[str, list] = defaultdict(list)
        for edge in problem.eligibility_graph.edges:
            variable = assignment_vars.get((edge.evidence_id, edge.requirement_id))
            if variable is None:
                continue
            for exception_ref in edge.exception_refs:
                exception_to_vars[exception_ref].append(variable)
        for exception_ref, variables in sorted(exception_to_vars.items()):
            used = model.new_bool_var(f"exception_used__{exception_ref}")
            for variable in variables:
                model.add(used >= variable)
            model.add(used <= sum(variables))
            exception_usage_vars.append(used)
        waiver_exception_count = len(
            {
                ref
                for refs in problem.eligibility_graph.waiver_exception_map.values()
                for ref in refs
            }
        )
        exception_count = sum(exception_usage_vars) + waiver_exception_count
        overlap_penalty = sum(overlap_penalty_terms)

        phases = [
            ("root_status_rank", root_rank),
            ("progress_score", progress_score),
        ]
        if objective.prefer_completed:
            phases.append(("completed_satisfied_nodes", completed_count))
        phases.append(("provisional_satisfied_nodes", provisional_count))
        if objective.minimize_exception_use:
            phases.append(("exception_restraint", -exception_count))
        if objective.minimize_discouraged_overlap:
            phases.append(("overlap_restraint", -overlap_penalty))
        if objective.preserve_flexible_evidence:
            phases.append(("scarcity_preservation", -flexibility_cost))
        if objective.minimize_assignments:
            phases.append(("assignment_efficiency", -assignment_count))

        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = 0
        phase_optima: dict[str, int] = {}
        last_assignments: list[Assignment] = []
        last_status_code = None
        has_incumbent = False
        limit_reached = False
        solve_calls = 0
        total_branches = 0
        total_conflicts = 0

        def remaining_seconds() -> float:
            return max(
                0.001,
                limits.time_limit_seconds - (perf_counter() - started),
            )

        def extract_assignments() -> list[Assignment]:
            return [
                Assignment(evidence_id=evidence_id, requirement_id=requirement_id)
                for (evidence_id, requirement_id), variable in assignment_vars.items()
                if solver.value(variable)
            ]

        def solve_model():
            nonlocal solve_calls, total_branches, total_conflicts
            solver.parameters.max_time_in_seconds = remaining_seconds()
            status = solver.solve(model)
            solve_calls += 1
            total_branches += int(solver.num_branches)
            total_conflicts += int(solver.num_conflicts)
            return status

        for phase_name, expression in phases:
            model.clear_assumptions()
            model.maximize(expression)
            status_code = solve_model()
            last_status_code = status_code
            if status_code == cp_model.OPTIMAL:
                optimum = int(solver.value(expression))
                phase_optima[phase_name] = optimum
                model.add(expression == optimum)
                last_assignments = extract_assignments()
                has_incumbent = True
                continue
            if status_code == cp_model.FEASIBLE:
                last_assignments = extract_assignments()
                has_incumbent = True
                limit_reached = True
                break
            if status_code == cp_model.UNKNOWN and has_incumbent:
                limit_reached = True
                break
            return self._terminal_without_solution(
                problem,
                support,
                solver,
                assignment_vars,
                status_code,
                started,
                phase_optima,
                solve_calls,
                total_branches,
                total_conflicts,
            )

        # The semantic objective is now fixed. Resolve the final canonical tuple
        # exactly. At each step, an empty suffix is preferred (tuple prefix rule);
        # otherwise the earliest feasible assignment edge becomes the next tuple
        # element. Assumptions let us probe alternatives without mutating the base
        # model until a canonical decision is proven.
        if not limit_reached:
            model.maximize(0)
            ordered_pairs = sorted(
                assignment_vars,
                key=lambda pair: (pair[1], pair[0]),
            )
            remaining_pairs = ordered_pairs
            while remaining_pairs:
                if (perf_counter() - started) >= limits.time_limit_seconds:
                    limit_reached = True
                    break

                model.clear_assumptions()
                model.add_assumptions(
                    [~assignment_vars[pair] for pair in remaining_pairs]
                )
                status_code = solve_model()
                last_status_code = status_code
                if status_code in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
                    for pair in remaining_pairs:
                        model.add(assignment_vars[pair] == 0)
                    last_assignments = extract_assignments()
                    has_incumbent = True
                    remaining_pairs = []
                    break
                if status_code == cp_model.UNKNOWN:
                    limit_reached = True
                    break

                chosen_index = None
                for index, pair in enumerate(remaining_pairs):
                    model.clear_assumptions()
                    assumptions = [
                        ~assignment_vars[earlier]
                        for earlier in remaining_pairs[:index]
                    ]
                    assumptions.append(assignment_vars[pair])
                    model.add_assumptions(assumptions)
                    status_code = solve_model()
                    last_status_code = status_code
                    if status_code in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
                        for earlier in remaining_pairs[:index]:
                            model.add(assignment_vars[earlier] == 0)
                        model.add(assignment_vars[pair] == 1)
                        last_assignments = extract_assignments()
                        has_incumbent = True
                        chosen_index = index
                        break
                    if status_code == cp_model.UNKNOWN:
                        limit_reached = True
                        break
                if limit_reached:
                    break
                if chosen_index is None:
                    return self._terminal_without_solution(
                        problem,
                        support,
                        solver,
                        assignment_vars,
                        cp_model.INFEASIBLE,
                        started,
                        phase_optima,
                        solve_calls,
                        total_branches,
                        total_conflicts,
                    )
                remaining_pairs = remaining_pairs[chosen_index + 1 :]

            model.clear_assumptions()
            if not limit_reached:
                model.maximize(0)
                status_code = solve_model()
                last_status_code = status_code
                if status_code in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
                    last_assignments = extract_assignments()
                    has_incumbent = True
                else:
                    limit_reached = True

        if not has_incumbent and assignment_vars and last_status_code in {
            cp_model.UNKNOWN,
            cp_model.INFEASIBLE,
            cp_model.MODEL_INVALID,
        }:
            return self._terminal_without_solution(
                problem,
                support,
                solver,
                assignment_vars,
                last_status_code,
                started,
                phase_optima,
                solve_calls,
                total_branches,
                total_conflicts,
            )

        solve_status = SolveStatus.LIMIT_REACHED if limit_reached else SolveStatus.OPTIMAL
        solution = make_solution(
            problem,
            self.name,
            solve_status,
            last_assignments,
            is_optimal=not limit_reached,
            profile=objective,
        )
        diagnostics = ()
        if limit_reached:
            diagnostics = (
                Diagnostic(
                    code="CPS-W001",
                    severity=Severity.WARNING,
                    message=(
                        "CP-SAT returned the best incumbent available before completing "
                        "all lexicographic or canonical proof phases."
                    ),
                    details={"completed_phases": list(phase_optima)},
                ),
            )
        return SolutionSet(
            backend=self.name,
            solve_status=solve_status,
            support=support,
            primary=solution,
            diagnostics=diagnostics,
            stats=SolverStats(
                states_explored=total_branches,
                candidate_edges=len(assignment_vars),
                assignments_selected=len(last_assignments),
                components=len(problem.components),
                wall_time_ms=(perf_counter() - started) * 1000,
                backend_details={
                    "conflicts": total_conflicts,
                    "solve_calls": solve_calls,
                    "objective_phases": len(phase_optima),
                    "canonical_pairs": len(assignment_vars),
                },
            ),
        )

    def _terminal_without_solution(
        self,
        problem: AllocationProblem,
        support: SupportAssessment,
        solver,
        assignment_vars,
        status_code: int,
        started: float,
        phase_optima: dict[str, int],
        solve_calls: int,
        total_branches: int,
        total_conflicts: int,
    ) -> SolutionSet:
        from ortools.sat.python import cp_model

        if status_code == cp_model.INFEASIBLE:
            status = SolveStatus.INFEASIBLE
        elif status_code == cp_model.UNKNOWN:
            status = SolveStatus.LIMIT_REACHED
        else:
            status = SolveStatus.ERROR
        return SolutionSet(
            backend=self.name,
            solve_status=status,
            support=support,
            diagnostics=(
                Diagnostic(
                    code="CPS-E002" if status != SolveStatus.LIMIT_REACHED else "CPS-W002",
                    severity=(
                        Severity.ERROR
                        if status != SolveStatus.LIMIT_REACHED
                        else Severity.WARNING
                    ),
                    message=f"CP-SAT terminated without a usable incumbent: {status.value}.",
                    details={"completed_phases": list(phase_optima)},
                ),
            ),
            stats=SolverStats(
                states_explored=total_branches,
                candidate_edges=len(assignment_vars),
                components=len(problem.components),
                wall_time_ms=(perf_counter() - started) * 1000,
                backend_details={
                    "conflicts": total_conflicts,
                    "solve_calls": solve_calls,
                },
            ),
        )
