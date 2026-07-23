from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field

from reqgraph.allocation import AllocationRun
from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import FrozenModel, ProvenanceRef
from reqgraph.contributions import ContributionLedger
from reqgraph.eligibility import EligibilityGraph, EligibilityState
from reqgraph.exceptions import ExceptionOverlayArtifact
from reqgraph.outcomes import OutcomeStatus, RequirementOutcome, iter_outcomes
from reqgraph.policies import PolicyResolution


class ExplanationCategory(StrEnum):
    OUTCOME = "outcome"
    ELIGIBILITY = "eligibility"
    ALLOCATION = "allocation"
    POLICY = "policy"
    EXCEPTION = "exception"
    OVERLAP = "overlap"
    UNCERTAINTY = "uncertainty"
    OBJECTIVE = "objective"


class ExplanationAudience(StrEnum):
    STUDENT = "student"
    ADVISOR = "advisor"
    ADMINISTRATOR = "administrator"
    DEVELOPER = "developer"


class DecisionFact(FrozenModel):
    fact_id: str
    code: str
    category: ExplanationCategory
    message: str
    subject_refs: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    rule_refs: tuple[str, ...] = ()
    exception_refs: tuple[str, ...] = ()
    parent_fact_ids: tuple[str, ...] = ()
    provenance: tuple[ProvenanceRef, ...] = ()
    details: dict[str, object] = Field(default_factory=dict)


class ExplanationGraph(FrozenModel):
    schema_version: Literal["explanation-graph.v1"] = "explanation-graph.v1"
    root_fact_ids: tuple[str, ...]
    facts: tuple[DecisionFact, ...]
    semantic_fingerprint: str


class ExplanationSection(FrozenModel):
    heading: str
    messages: tuple[str, ...]
    fact_ids: tuple[str, ...]


class ExplanationProjection(FrozenModel):
    schema_version: Literal["explanation-projection.v1"] = "explanation-projection.v1"
    audience: ExplanationAudience
    summary: str
    sections: tuple[ExplanationSection, ...]
    source_graph_fingerprint: str


def _fact_id(code: str, *parts: str) -> str:
    fingerprint = semantic_fingerprint({"code": code, "parts": parts}).split(":", 1)[1]
    return f"fact:{fingerprint[:16]}"


def _outcome_facts(outcome: RequirementOutcome) -> list[DecisionFact]:
    facts: list[DecisionFact] = []
    for item in iter_outcomes(outcome):
        if item.facts:
            for index, source in enumerate(item.facts):
                facts.append(
                    DecisionFact(
                        fact_id=_fact_id(source.code, item.requirement_id, str(index)),
                        code=source.code,
                        category=(
                            ExplanationCategory.UNCERTAINTY
                            if item.status == OutcomeStatus.INDETERMINATE
                            else ExplanationCategory.OUTCOME
                        ),
                        message=source.message,
                        subject_refs=(item.requirement_id,),
                        evidence_refs=item.contributing_evidence,
                        rule_refs=source.rule_refs or item.applied_policy_refs,
                        exception_refs=source.exception_refs or item.applied_exception_refs,
                        details={
                            **source.details,
                            "status": item.status.value,
                            "satisfied_amount": item.satisfied_amount,
                            "required_amount": item.required_amount,
                            "remaining_amount": item.remaining_amount,
                        },
                    )
                )
        else:
            facts.append(
                DecisionFact(
                    fact_id=_fact_id("OUTCOME", item.requirement_id),
                    code="OUTCOME",
                    category=ExplanationCategory.OUTCOME,
                    message=f"Requirement is {item.status.value}.",
                    subject_refs=(item.requirement_id,),
                    evidence_refs=item.contributing_evidence,
                    rule_refs=item.applied_policy_refs,
                    exception_refs=item.applied_exception_refs,
                )
            )
    return facts


def build_explanation_graph(
    graph: EligibilityGraph,
    run: AllocationRun,
    contribution_ledger: ContributionLedger,
    *,
    policy_resolution: PolicyResolution | None = None,
    exception_overlay: ExceptionOverlayArtifact | None = None,
) -> ExplanationGraph:
    primary = run.solution_set.primary
    if primary is None:
        facts = tuple(
            DecisionFact(
                fact_id=_fact_id(item.code, str(index)),
                code=item.code,
                category=ExplanationCategory.UNCERTAINTY,
                message=item.message,
                subject_refs=item.entity_refs,
                details=item.details,
            )
            for index, item in enumerate(run.diagnostics)
        )
        return ExplanationGraph(
            root_fact_ids=tuple(item.fact_id for item in facts),
            facts=facts,
            semantic_fingerprint=semantic_fingerprint(facts),
        )

    facts = _outcome_facts(primary.root_outcome)
    facts.append(
        DecisionFact(
            fact_id=_fact_id("ROOT_OUTCOME", primary.root_outcome.requirement_id),
            code="ROOT_OUTCOME",
            category=(
                ExplanationCategory.UNCERTAINTY
                if primary.root_outcome.status == OutcomeStatus.INDETERMINATE
                else ExplanationCategory.OUTCOME
            ),
            message=(
                f"The governing requirement program is "
                f"{primary.root_outcome.status.value}."
            ),
            subject_refs=(primary.root_outcome.requirement_id,),
            evidence_refs=primary.root_outcome.contributing_evidence,
            rule_refs=primary.root_outcome.applied_policy_refs,
            exception_refs=primary.root_outcome.applied_exception_refs,
            details={
                "status": primary.root_outcome.status.value,
                "backend": primary.backend.value,
            },
        )
    )
    selected_pairs = {assignment.key for assignment in primary.assignments}
    for edge in graph.edges:
        for index, predicate in enumerate(edge.facts):
            facts.append(
                DecisionFact(
                    fact_id=_fact_id(
                        f"ELIGIBILITY_{predicate.predicate}",
                        edge.evidence_id,
                        edge.requirement_id,
                        str(index),
                    ),
                    code=f"ELIGIBILITY_{predicate.predicate.upper()}",
                    category=(
                        ExplanationCategory.UNCERTAINTY
                        if predicate.state == EligibilityState.UNKNOWN
                        else ExplanationCategory.ELIGIBILITY
                    ),
                    message=predicate.message,
                    subject_refs=(edge.requirement_id,),
                    evidence_refs=(edge.evidence_id,),
                    rule_refs=predicate.policy_refs,
                    exception_refs=predicate.exception_refs,
                    details={
                        "state": predicate.state.value,
                        "actual": predicate.actual,
                        "expected": predicate.expected,
                    },
                )
            )
        if edge.state == EligibilityState.ELIGIBLE:
            selected = (edge.evidence_id, edge.requirement_id) in selected_pairs
            facts.append(
                DecisionFact(
                    fact_id=_fact_id(
                        "ASSIGNMENT_SELECTED" if selected else "ELIGIBLE_NOT_SELECTED",
                        edge.evidence_id,
                        edge.requirement_id,
                    ),
                    code=("ASSIGNMENT_SELECTED" if selected else "ELIGIBLE_NOT_SELECTED"),
                    category=ExplanationCategory.ALLOCATION,
                    message=(
                        "Eligible evidence was selected for this requirement."
                        if selected
                        else "Evidence was eligible but not selected in the primary allocation."
                    ),
                    subject_refs=(edge.requirement_id,),
                    evidence_refs=(edge.evidence_id,),
                    rule_refs=edge.policy_refs,
                    exception_refs=edge.exception_refs,
                )
            )

    if policy_resolution is not None:
        for field_name, layer_id in sorted(policy_resolution.field_sources.items()):
            facts.append(
                DecisionFact(
                    fact_id=_fact_id("POLICY_FIELD_SOURCE", field_name, layer_id),
                    code="POLICY_FIELD_SOURCE",
                    category=ExplanationCategory.POLICY,
                    message=f"Effective policy field {field_name} came from layer {layer_id}.",
                    subject_refs=(field_name,),
                    rule_refs=(layer_id,),
                )
            )
    if exception_overlay is not None:
        for item in exception_overlay.facts:
            facts.append(
                DecisionFact(
                    fact_id=_fact_id("EXCEPTION", item.exception_id, item.status),
                    code=f"EXCEPTION_{item.status.upper()}",
                    category=ExplanationCategory.EXCEPTION,
                    message=item.message,
                    subject_refs=item.entity_refs,
                    exception_refs=(item.exception_id,),
                    details={"operation": item.operation.value, "status": item.status},
                )
            )

    for observation in contribution_ledger.overlap_observations:
        facts.append(
            DecisionFact(
                fact_id=_fact_id("OVERLAP", observation.rule_id),
                code=("OVERLAP_VIOLATION" if observation.violated else "OVERLAP_OBSERVATION"),
                category=ExplanationCategory.OVERLAP,
                message=(
                    f"{observation.count} evidence item(s) are shared; "
                    f"limit is {observation.limit if observation.limit is not None else 'unbounded'}."
                ),
                subject_refs=(observation.rule_id,),
                evidence_refs=observation.shared_evidence_ids,
                rule_refs=(observation.rule_id,),
                details={
                    "count": observation.count,
                    "limit": observation.limit,
                    "violated": observation.violated,
                    "discouraged_penalty": observation.discouraged_penalty,
                },
            )
        )

    facts.append(
        DecisionFact(
            fact_id=_fact_id("OBJECTIVE_VECTOR", *map(str, primary.objective.as_tuple())),
            code="OBJECTIVE_VECTOR",
            category=ExplanationCategory.OBJECTIVE,
            message="The primary allocation was selected by the configured lexicographic objective.",
            details={
                "objective_vector": list(primary.objective.as_tuple()),
                "canonical_key": list(primary.canonical_key),
                "backend": primary.backend.value,
            },
        )
    )

    deduplicated = {item.fact_id: item for item in facts}
    ordered = tuple(deduplicated[key] for key in sorted(deduplicated))
    root_fact_ids = tuple(
        item.fact_id
        for item in ordered
        if item.category in {ExplanationCategory.OUTCOME, ExplanationCategory.UNCERTAINTY}
        and run.problem.program.root.node_id in item.subject_refs
    )
    payload = {"roots": root_fact_ids, "facts": ordered}
    return ExplanationGraph(
        root_fact_ids=root_fact_ids,
        facts=ordered,
        semantic_fingerprint=semantic_fingerprint(payload),
    )


def project_explanation(
    graph: ExplanationGraph,
    audience: ExplanationAudience | str = ExplanationAudience.STUDENT,
) -> ExplanationProjection:
    audience = ExplanationAudience(audience)
    by_category: dict[ExplanationCategory, list[DecisionFact]] = {}
    for fact in graph.facts:
        by_category.setdefault(fact.category, []).append(fact)

    allowed = {
        ExplanationAudience.STUDENT: {
            ExplanationCategory.OUTCOME,
            ExplanationCategory.ALLOCATION,
            ExplanationCategory.UNCERTAINTY,
            ExplanationCategory.EXCEPTION,
        },
        ExplanationAudience.ADVISOR: set(ExplanationCategory),
        ExplanationAudience.ADMINISTRATOR: set(ExplanationCategory),
        ExplanationAudience.DEVELOPER: set(ExplanationCategory),
    }[audience]
    sections: list[ExplanationSection] = []
    for category in ExplanationCategory:
        facts = by_category.get(category, [])
        if category not in allowed or not facts:
            continue
        visible = facts
        if audience == ExplanationAudience.STUDENT and category == ExplanationCategory.ALLOCATION:
            visible = [fact for fact in facts if fact.code == "ASSIGNMENT_SELECTED"]
        sections.append(
            ExplanationSection(
                heading=category.value.replace("_", " ").title(),
                messages=tuple(fact.message for fact in visible),
                fact_ids=tuple(fact.fact_id for fact in visible),
            )
        )
    root_messages = [
        fact.message for fact in graph.facts if fact.fact_id in graph.root_fact_ids
    ]
    summary = root_messages[0] if root_messages else "No root explanation was produced."
    return ExplanationProjection(
        audience=audience,
        summary=summary,
        sections=tuple(sections),
        source_graph_fingerprint=graph.semantic_fingerprint,
    )
