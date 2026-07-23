from __future__ import annotations

from datetime import date

from reqgraph.audit import run_audit
from reqgraph.compiler import compile_program
from reqgraph.eligibility import build_eligibility_graph
from reqgraph.evidence import AttemptStatus, EvidenceOrigin, EvidenceSnapshot
from reqgraph.outcomes import OutcomeStatus, iter_outcomes
from reqgraph.policies import (
    AcademicPolicySet,
    PolicyLayer,
    PolicyStack,
    RepeatRule,
    TransferCreditLimit,
    resolve_policy_stack,
)
from reqgraph.temporal import EffectiveInterval, TemporalContext


def aggregate_program():
    return {
        "program_id": "demo:aggregates",
        "version": "1",
        "title": "Aggregate semantics",
        "courses": [
            {
                "course_id": "DEMO:CSE:151",
                "version": "1",
                "subject": "CSE",
                "number": "151",
                "units": 4,
                "tags": ["upper_division", "major"],
            },
            {
                "course_id": "DEMO:MATH:180",
                "version": "1",
                "subject": "MATH",
                "number": "180",
                "units": 4,
                "tags": ["upper_division", "major"],
            },
        ],
        "root": {
            "kind": "all_of",
            "node_id": "root",
            "children": [
                {
                    "kind": "exact_course",
                    "node_id": "major-core",
                    "scope_id": "major",
                    "course_id": "DEMO:CSE:151",
                },
                {
                    "kind": "credit_minimum",
                    "node_id": "total-credits",
                    "scope_id": "degree",
                    "credits": 8,
                },
                {
                    "kind": "distinct_count",
                    "node_id": "subject-breadth",
                    "scope_id": "degree",
                    "count": 2,
                    "distinct_by": "subject",
                },
                {
                    "kind": "gpa_minimum",
                    "node_id": "major-gpa",
                    "scope_id": "major",
                    "minimum_gpa": 3.0,
                    "minimum_graded_credits": 8,
                },
            ],
        },
    }


def aggregate_evidence():
    return EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:aggregates",
            "version": "1",
            "student_id": "student:1",
            "items": [
                {
                    "evidence_id": "attempt:cse",
                    "course_id": "DEMO:CSE:151",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                },
                {
                    "evidence_id": "attempt:math",
                    "course_id": "DEMO:MATH:180",
                    "status": "completed",
                    "grade": "B",
                    "units_earned": 4,
                },
            ],
        }
    )


def test_policy_stack_resolves_temporal_precedence_deterministically():
    stack = PolicyStack(
        stack_id="policy:stack",
        version="3",
        layers=(
            PolicyLayer(
                layer_id="institution",
                version="1",
                priority=10,
                repeat_rule=RepeatRule.LATEST,
            ),
            PolicyLayer(
                layer_id="program",
                version="2",
                priority=20,
                repeat_rule=RepeatRule.HIGHEST_GRADE,
            ),
            PolicyLayer(
                layer_id="future",
                version="1",
                priority=30,
                repeat_rule=RepeatRule.ALL_ATTEMPTS,
                effective_interval=EffectiveInterval(valid_from=date(2027, 1, 1)),
            ),
        ),
    )
    result = resolve_policy_stack(stack, TemporalContext(as_of=date(2026, 7, 1)))
    assert result.effective_policy.repeat_rule == RepeatRule.HIGHEST_GRADE
    assert result.field_sources["repeat_rule"] == "program"
    assert result.active_layer_ids == ("institution", "program")
    assert result.ignored_layer_ids == ("future",)


def test_aggregate_evidence_can_contribute_without_consuming_exclusive_slot():
    result = run_audit(
        aggregate_program(),
        aggregate_evidence(),
        context=TemporalContext(as_of=date(2026, 7, 1)),
        backend="exhaustive",
    )
    assert result.status == OutcomeStatus.SATISFIED
    assert result.certificate is not None
    assert len(result.certificate.assignments) == 1
    assert result.certificate.assignments[0].requirement_id == "major-core"
    ledger = result.contribution_ledger
    assert ledger is not None
    assert len(ledger.aggregates) == 3
    aggregate_ids = {item.requirement_id for item in ledger.aggregates}
    assert aggregate_ids == {"total-credits", "subject-breadth", "major-gpa"}
    assert {item.evidence_id for item in ledger.consumptions} == {"canonical:DEMO:CSE:151"}


def test_transfer_credit_cap_limits_recognized_aggregate_amount():
    program = aggregate_program()
    evidence = aggregate_evidence().model_copy(
        update={
            "items": tuple(
                item.model_copy(update={"origin": EvidenceOrigin.TRANSFER})
                for item in aggregate_evidence().items
            )
        }
    )
    policy = AcademicPolicySet(
        transfer_credit_limits=(
            TransferCreditLimit(rule_id="transfer-cap", max_credits=4),
        )
    )
    compiled = compile_program(program)
    graph = build_eligibility_graph(compiled.normalized_program, evidence, policy)
    result = run_audit(program, evidence, policy, backend="exhaustive")
    assert result.status == OutcomeStatus.UNSATISFIED
    outcomes = {item.requirement_id: item for item in iter_outcomes(result.certificate.root_outcome)}
    assert outcomes["total-credits"].satisfied_amount == 4
    aggregate = next(
        item for item in result.contribution_ledger.aggregates if item.requirement_id == "total-credits"
    )
    assert aggregate.measurement.metadata["raw_total"] == 8
    assert aggregate.measurement.total_amount == 4
    assert aggregate.measurement.policy_refs == ("transfer-cap",)
    assert graph.effective_policy.transfer_credit_limits[0].rule_id == "transfer-cap"


def test_in_progress_aggregate_is_provisional_not_completed():
    evidence = aggregate_evidence().model_copy(
        update={
            "items": (
                aggregate_evidence().items[0],
                aggregate_evidence().items[1].model_copy(update={"status": AttemptStatus.IN_PROGRESS}),
            )
        }
    )
    result = run_audit(aggregate_program(), evidence, backend="exhaustive")
    outcomes = {item.requirement_id: item for item in iter_outcomes(result.certificate.root_outcome)}
    assert outcomes["total-credits"].status == OutcomeStatus.PROVISIONALLY_SATISFIED
    assert outcomes["subject-breadth"].status == OutcomeStatus.PROVISIONALLY_SATISFIED
    assert outcomes["major-gpa"].status == OutcomeStatus.PROVISIONALLY_SATISFIED
    assert result.status == OutcomeStatus.PROVISIONALLY_SATISFIED


def test_out_of_interval_base_policy_is_ignored_with_diagnostic():
    expired = AcademicPolicySet(
        policy_id="expired-policy",
        repeat_rule=RepeatRule.ALL_ATTEMPTS,
        effective_interval=EffectiveInterval(valid_until=date(2025, 12, 31)),
    )
    result = resolve_policy_stack(None, TemporalContext(as_of=date(2026, 7, 1)), expired)
    assert result.effective_policy.repeat_rule == RepeatRule.HIGHEST_GRADE
    assert any(item.code == "POL-W002" for item in result.diagnostics)
