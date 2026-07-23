from __future__ import annotations

from reqgraph.canonical import semantic_fingerprint
from reqgraph_scenarios.models import (
    ScenarioDiffEntry,
    ScenarioExecution,
    ScenarioSemanticDiff,
)


def _primary_run(execution: ScenarioExecution):
    run = execution.oracle.authoritative_run
    if run is None:
        run = next((item for item in execution.runs if item.solution_set.primary is not None), None)
    return run


def _semantic_assignment_key(run) -> tuple[str, ...] | None:
    if run is None or run.solution_set.primary is None:
        return None
    aliases = {
        item.canonical_id: (item.selected_attempt_ids[0] if item.selected_attempt_ids else item.canonical_id)
        for item in run.problem.eligibility_graph.evidence
    }
    return tuple(
        sorted(
            f"{assignment.requirement_id}<-{aliases.get(assignment.evidence_id, assignment.evidence_id)}"
            for assignment in run.solution_set.primary.assignments
        )
    )


def compare_scenario_executions(
    left: ScenarioExecution,
    right: ScenarioExecution,
) -> ScenarioSemanticDiff:
    divergences: list[ScenarioDiffEntry] = []
    if left.status != right.status:
        divergences.append(
            ScenarioDiffEntry(
                path="execution.status",
                category="status",
                left=left.status.value,
                right=right.status.value,
                message="Scenario execution status differs.",
            )
        )
    left_run = _primary_run(left)
    right_run = _primary_run(right)
    left_primary = left_run.solution_set.primary if left_run is not None else None
    right_primary = right_run.solution_set.primary if right_run is not None else None
    left_status = left_primary.root_outcome.status.value if left_primary else None
    right_status = right_primary.root_outcome.status.value if right_primary else None
    if left_status != right_status:
        divergences.append(
            ScenarioDiffEntry(
                path="solution.root_status",
                category="status",
                left=left_status,
                right=right_status,
                message="Root requirement outcome differs.",
            )
        )
    left_objective = left_primary.objective.as_tuple() if left_primary else None
    right_objective = right_primary.objective.as_tuple() if right_primary else None
    if left_objective != right_objective:
        divergences.append(
            ScenarioDiffEntry(
                path="solution.objective",
                category="objective",
                left=list(left_objective) if left_objective else None,
                right=list(right_objective) if right_objective else None,
                message="Semantic objective vector differs.",
            )
        )
    left_assignments = _semantic_assignment_key(left_run)
    right_assignments = _semantic_assignment_key(right_run)
    if left_assignments != right_assignments:
        divergences.append(
            ScenarioDiffEntry(
                path="solution.assignments",
                category="assignment",
                left=list(left_assignments) if left_assignments else None,
                right=list(right_assignments) if right_assignments else None,
                message="Canonical assignment selection differs.",
            )
        )
    if left.coverage != right.coverage:
        divergences.append(
            ScenarioDiffEntry(
                path="coverage",
                category="coverage",
                left=left.coverage.model_dump(mode="json", exclude_none=True),
                right=right.coverage.model_dump(mode="json", exclude_none=True),
                message="Coverage signature differs.",
            )
        )
    payload = {"left": left.semantic_fingerprint, "right": right.semantic_fingerprint, "divergences": divergences}
    return ScenarioSemanticDiff(
        equivalent=not divergences,
        first_divergence=divergences[0] if divergences else None,
        divergences=tuple(divergences),
        semantic_fingerprint=semantic_fingerprint(payload),
    )
