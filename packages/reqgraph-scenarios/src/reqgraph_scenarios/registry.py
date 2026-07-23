from __future__ import annotations

from typing import Literal

from reqgraph.common import FrozenModel
from reqgraph_scenarios.models import ScenarioFamily


class ScenarioFamilyDefinition(FrozenModel):
    family: ScenarioFamily
    name: str
    central_question: str
    primitive_targets: tuple[str, ...] = ()
    interaction_targets: tuple[str, ...] = ()
    explanation_targets: tuple[str, ...] = ()
    status_targets: tuple[str, ...] = ()
    stability: Literal["core", "extension"] = "core"


FAMILY_REGISTRY: dict[ScenarioFamily, ScenarioFamilyDefinition] = {
    ScenarioFamily.REQUIREMENT: ScenarioFamilyDefinition(
        family=ScenarioFamily.REQUIREMENT,
        name="Requirement composition",
        central_question="Does the normalized program express the intended logical structure?",
        primitive_targets=("all_of", "any_of", "at_least", "at_most", "exactly", "course_count"),
        interaction_targets=("normalization_invariance", "invalid_cardinality", "reference_cycle"),
        status_targets=("satisfied", "unsatisfied", "invalid_program"),
    ),
    ScenarioFamily.ELIGIBILITY: ScenarioFamilyDefinition(
        family=ScenarioFamily.ELIGIBILITY,
        name="Eligibility",
        central_question="Which evidence can satisfy which requirements, and why?",
        primitive_targets=("exact_identity", "group_membership", "grade", "units", "residency"),
        interaction_targets=("multiple_reasons", "pending_equivalency", "cross_listing"),
        explanation_targets=("ELIGIBLE", "INELIGIBLE", "UNKNOWN"),
    ),
    ScenarioFamily.ALLOCATION: ScenarioFamilyDefinition(
        family=ScenarioFamily.ALLOCATION,
        name="Allocation",
        central_question="Can contested evidence be assigned to produce the best legal result?",
        primitive_targets=("demand", "capacity", "assignment"),
        interaction_targets=("alternating_path", "hall_deficiency", "symmetry", "decomposition"),
        status_targets=("satisfied", "unsatisfied", "indeterminate"),
    ),
    ScenarioFamily.CONSUMPTION: ScenarioFamilyDefinition(
        family=ScenarioFamily.CONSUMPTION,
        name="Consumption and sharing",
        central_question="How may evidence be reused across dimensions and scopes?",
        primitive_targets=("exclusive_slot", "credit_aggregate", "gpa_aggregate", "overlap"),
        interaction_targets=("bounded_overlap", "asymmetric_sharing", "sharing_exception"),
    ),
    ScenarioFamily.AGGREGATION: ScenarioFamilyDefinition(
        family=ScenarioFamily.AGGREGATION,
        name="Aggregation",
        central_question="How do credits, GPA, residency, and distinctness compose?",
        primitive_targets=("credit_minimum", "gpa_minimum", "distinct_count"),
        interaction_targets=("repeat_then_aggregate", "transfer_cap", "multi_aggregate_reuse"),
    ),
    ScenarioFamily.EVIDENCE: ScenarioFamilyDefinition(
        family=ScenarioFamily.EVIDENCE,
        name="Evidence normalization",
        central_question="Which attempts or equivalencies constitute usable canonical evidence?",
        primitive_targets=("completed", "in_progress", "failed", "repeat", "transfer"),
        interaction_targets=("source_conflict", "cross_list_duplicate", "corrected_snapshot"),
    ),
    ScenarioFamily.POLICY: ScenarioFamilyDefinition(
        family=ScenarioFamily.POLICY,
        name="Policy",
        central_question="How do institution and program policies affect effective semantics?",
        primitive_targets=("repeat_policy", "grade_policy", "overlap_policy", "transfer_limit"),
        interaction_targets=("policy_precedence", "policy_conflict", "temporal_policy"),
    ),
    ScenarioFamily.EXCEPTION: ScenarioFamilyDefinition(
        family=ScenarioFamily.EXCEPTION,
        name="Exceptions",
        central_question="How do student-specific overlays alter the default result?",
        primitive_targets=("waiver", "substitution", "exclusion", "threshold_override", "sharing_permission"),
        interaction_targets=("exception_conflict", "revocation", "catalog_scoped_exception"),
    ),
    ScenarioFamily.VERSIONING: ScenarioFamilyDefinition(
        family=ScenarioFamily.VERSIONING,
        name="Versioning",
        central_question="Which program, policy, evidence, and exception versions govern the audit?",
        primitive_targets=("effective_interval", "catalog_version", "historical_replay"),
        interaction_targets=("future_rule", "expired_equivalency", "retroactive_correction"),
    ),
    ScenarioFamily.UNCERTAINTY: ScenarioFamilyDefinition(
        family=ScenarioFamily.UNCERTAINTY,
        name="Uncertainty",
        central_question="What is false versus merely unresolved?",
        primitive_targets=("unknown_eligibility", "missing_grade", "pending_evidence", "conflicting_source"),
        interaction_targets=("unknown_any_of", "unknown_allocation", "irrelevant_missing_data"),
        status_targets=("indeterminate", "provisionally_satisfied"),
    ),
    ScenarioFamily.OBJECTIVE: ScenarioFamilyDefinition(
        family=ScenarioFamily.OBJECTIVE,
        name="Optimization",
        central_question="Which legal allocation is preferred and why?",
        primitive_targets=("objective_vector", "canonical_tie_break", "scarcity_preservation"),
        interaction_targets=("multiple_optima", "best_partial", "profile_switch"),
    ),
    ScenarioFamily.EXPLANATION: ScenarioFamilyDefinition(
        family=ScenarioFamily.EXPLANATION,
        name="Explanation",
        central_question="Can every consequential decision be justified from structured facts?",
        primitive_targets=("selected", "not_selected", "ineligible", "unmet", "waived"),
        interaction_targets=("audience_projection", "alternative_optimum", "first_divergence"),
    ),
}


def family_registry() -> tuple[ScenarioFamilyDefinition, ...]:
    return tuple(FAMILY_REGISTRY[family] for family in ScenarioFamily)
