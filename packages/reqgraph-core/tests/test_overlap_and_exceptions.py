from __future__ import annotations

from datetime import date

from reqgraph.audit import run_audit
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.exceptions import ExceptionSetVersion, apply_exception_set
from reqgraph.outcomes import OutcomeStatus, iter_outcomes
from reqgraph.policies import AcademicPolicySet, OverlapRule
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.temporal import EffectiveInterval, TemporalContext


def overlap_program():
    return {
        "program_id": "demo:major-minor",
        "version": "1",
        "title": "Major and minor",
        "catalog_id": "catalog:2026",
        "courses": [
            {
                "course_id": "DEMO:CSE:151B",
                "version": "1",
                "subject": "CSE",
                "number": "151B",
                "units": 4,
                "level": 151,
                "tags": ["upper_division", "ml"],
            },
            {
                "course_id": "DEMO:PHIL:174",
                "version": "1",
                "subject": "PHIL",
                "number": "174",
                "units": 4,
                "level": 174,
                "tags": ["upper_division"],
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
                    "course_id": "DEMO:CSE:151B",
                },
                {
                    "kind": "course_selector",
                    "node_id": "minor-elective",
                    "scope_id": "minor",
                    "required_tags": ["upper_division"],
                },
                {
                    "kind": "credit_minimum",
                    "node_id": "degree-credits",
                    "scope_id": "degree",
                    "credits": 4,
                },
            ],
        },
    }


def one_course_evidence():
    return EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:overlap",
            "version": "1",
            "student_id": "student:1",
            "items": [
                {
                    "evidence_id": "attempt:flexible",
                    "course_id": "DEMO:CSE:151B",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                }
            ],
        }
    )


def overlap_policy():
    return AcademicPolicySet(
        overlap_rules=(
            OverlapRule(
                rule_id="major-minor-overlap",
                left_scope_id="major",
                right_scope_id="minor",
            ),
        )
    )


def test_prohibited_overlap_prevents_double_scope_assignment_but_not_credit_aggregate():
    result = run_audit(
        overlap_program(), one_course_evidence(), overlap_policy(), backend="exhaustive"
    )
    assert result.status == OutcomeStatus.UNSATISFIED
    assert len(result.certificate.assignments) == 1
    aggregate = next(
        item for item in result.contribution_ledger.aggregates if item.requirement_id == "degree-credits"
    )
    assert aggregate.measurement.total_amount == 4
    assert result.contribution_ledger.overlap_observations[0].count == 0


def test_sharing_exception_permits_specific_cross_scope_reuse():
    exceptions = ExceptionSetVersion.model_validate(
        {
            "exception_set_id": "exceptions:sharing",
            "version": "1",
            "exceptions": [
                {
                    "kind": "sharing_permission",
                    "exception_id": "exception:share-flexible",
                    "left_scope_id": "major",
                    "right_scope_id": "minor",
                    "evidence_id": "attempt:flexible",
                }
            ],
        }
    )
    result = run_audit(
        overlap_program(),
        one_course_evidence(),
        overlap_policy(),
        exceptions=exceptions,
        backend="exhaustive",
    )
    assert result.status == OutcomeStatus.SATISFIED
    assert len(result.certificate.assignments) == 2
    observation = result.contribution_ledger.overlap_observations[0]
    assert observation.count == 1
    assert observation.limit == 1
    assert not observation.violated
    assert any(fact.code == "EXCEPTION_APPLIED" for fact in result.explanation_graph.facts)


def test_waiver_and_substitution_are_explicit_and_provenanced():
    evidence = EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:substitution",
            "version": "1",
            "student_id": "student:1",
            "items": [
                {
                    "evidence_id": "attempt:phil",
                    "course_id": "DEMO:PHIL:174",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                }
            ],
        }
    )
    exceptions = ExceptionSetVersion.model_validate(
        {
            "exception_set_id": "exceptions:substitution-waiver",
            "version": "1",
            "exceptions": [
                {
                    "kind": "substitution",
                    "exception_id": "exception:substitute-phil",
                    "target_requirement_id": "major-core",
                    "evidence_id": "attempt:phil",
                },
                {
                    "kind": "waiver",
                    "exception_id": "exception:waive-minor",
                    "target_requirement_id": "minor-elective",
                },
            ],
        }
    )
    result = run_audit(overlap_program(), evidence, exceptions=exceptions, backend="exhaustive")
    assert result.status == OutcomeStatus.SATISFIED
    outcomes = {item.requirement_id: item for item in iter_outcomes(result.certificate.root_outcome)}
    assert outcomes["minor-elective"].applied_exception_refs == ("exception:waive-minor",)
    selected_edge = next(
        edge
        for edge in result.eligibility_graph.edges
        if edge.evidence_id == "canonical:DEMO:PHIL:174" and edge.requirement_id == "major-core"
    )
    assert selected_edge.state.value == "eligible"
    assert selected_edge.exception_refs == ("exception:substitute-phil",)


def test_threshold_override_and_evidence_reclassification_preserve_base_inputs():
    program = RequirementProgramVersion.model_validate(
        {
            "program_id": "demo:threshold",
            "version": "1",
            "title": "Threshold",
            "courses": [{"course_id": "DEMO:CSE:151", "units": 4}],
            "root": {
                "kind": "all_of",
                "node_id": "root",
                "children": [
                    {
                        "kind": "exact_course",
                        "node_id": "core",
                        "course_id": "DEMO:CSE:151",
                        "constraints": {"minimum_grade": "B"},
                    },
                    {
                        "kind": "credit_minimum",
                        "node_id": "credits",
                        "credits": 8,
                    },
                ],
            },
        }
    )
    evidence = EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:threshold",
            "version": "1",
            "student_id": "student:1",
            "items": [
                {
                    "evidence_id": "attempt:core",
                    "course_id": "DEMO:CSE:151",
                    "status": "completed",
                    "grade": "C",
                    "units_earned": 4,
                }
            ],
        }
    )
    exceptions = ExceptionSetVersion.model_validate(
        {
            "exception_set_id": "exceptions:threshold",
            "version": "1",
            "exceptions": [
                {
                    "kind": "threshold_override",
                    "exception_id": "exception:grade",
                    "target_requirement_id": "core",
                    "field": "minimum_grade",
                    "value": "C",
                },
                {
                    "kind": "threshold_override",
                    "exception_id": "exception:credits",
                    "target_requirement_id": "credits",
                    "field": "credits",
                    "value": 4,
                },
                {
                    "kind": "evidence_reclassification",
                    "exception_id": "exception:origin",
                    "evidence_id": "attempt:core",
                    "origin": "manual",
                },
            ],
        }
    )
    overlay = apply_exception_set(program, evidence, exceptions)
    assert program.root.children[0].constraints.minimum_grade == "B"
    assert overlay.effective_program.root.children[0].constraints.minimum_grade == "C"
    assert program.root.children[1].credits == 8
    assert overlay.effective_program.root.children[1].credits == 4
    assert evidence.items[0].origin.value == "home"
    assert overlay.effective_evidence.items[0].origin.value == "manual"


def test_expired_exception_is_ignored_without_mutating_current_result():
    exceptions = ExceptionSetVersion.model_validate(
        {
            "exception_set_id": "exceptions:expired",
            "version": "1",
            "exceptions": [
                {
                    "kind": "waiver",
                    "exception_id": "exception:expired",
                    "target_requirement_id": "major-core",
                    "effective_interval": {
                        "valid_from": "2025-01-01",
                        "valid_until": "2025-12-31",
                    },
                }
            ],
        }
    )
    overlay = apply_exception_set(
        RequirementProgramVersion.model_validate(overlap_program()),
        one_course_evidence(),
        exceptions,
        TemporalContext(as_of=date(2026, 1, 1)),
    )
    assert not overlay.waived_requirement_ids
    assert overlay.facts[0].status == "ignored"


def test_conflicting_exception_fields_use_explicit_priority_and_emit_diagnostic():
    program = RequirementProgramVersion.model_validate(
        {
            "program_id": "demo:conflict",
            "version": "1",
            "title": "Conflict",
            "courses": [{"course_id": "DEMO:CSE:1", "units": 4}],
            "root": {
                "kind": "exact_course",
                "node_id": "core",
                "course_id": "DEMO:CSE:1",
                "constraints": {"minimum_grade": "B"},
            },
        }
    )
    evidence = EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:conflict",
            "version": "1",
            "student_id": "student:1",
            "items": [
                {
                    "evidence_id": "attempt:core",
                    "course_id": "DEMO:CSE:1",
                    "status": "completed",
                    "grade": "C",
                    "units_earned": 4,
                }
            ],
        }
    )
    exceptions = ExceptionSetVersion.model_validate(
        {
            "exception_set_id": "exceptions:conflict",
            "version": "1",
            "exceptions": [
                {
                    "kind": "threshold_override",
                    "exception_id": "exception:lower",
                    "priority": 10,
                    "target_requirement_id": "core",
                    "field": "minimum_grade",
                    "value": "C",
                },
                {
                    "kind": "threshold_override",
                    "exception_id": "exception:higher",
                    "priority": 20,
                    "target_requirement_id": "core",
                    "field": "minimum_grade",
                    "value": "D",
                },
            ],
        }
    )
    overlay = apply_exception_set(program, evidence, exceptions)
    assert overlay.effective_program.root.constraints.minimum_grade == "D"
    assert any(item.code == "EXC-W002" for item in overlay.diagnostics)


def test_exclusion_removes_specific_eligibility_edge():
    evidence = EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:exclusion",
            "version": "1",
            "student_id": "student:1",
            "items": [
                {
                    "evidence_id": "attempt:flexible",
                    "course_id": "DEMO:CSE:151B",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                },
                {
                    "evidence_id": "attempt:general",
                    "course_id": "DEMO:PHIL:174",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                },
            ],
        }
    )
    exceptions = ExceptionSetVersion.model_validate(
        {
            "exception_set_id": "exceptions:exclusion",
            "version": "1",
            "exceptions": [
                {
                    "kind": "exclusion",
                    "exception_id": "exception:exclude-flexible-minor",
                    "evidence_id": "attempt:flexible",
                    "target_requirement_id": "minor-elective",
                }
            ],
        }
    )
    result = run_audit(overlap_program(), evidence, exceptions=exceptions, backend="exhaustive")
    edge = next(
        item
        for item in result.eligibility_graph.edges
        if item.evidence_id == "canonical:DEMO:CSE:151B" and item.requirement_id == "minor-elective"
    )
    assert edge.state.value == "ineligible"
    assert edge.exception_refs == ("exception:exclude-flexible-minor",)
    assert result.status == OutcomeStatus.SATISFIED


def test_forced_assignment_is_a_hard_constraint_even_when_it_reduces_completion():
    from reqgraph.solvers.service import solve_program

    program = overlap_program()
    program["root"]["children"] = program["root"]["children"][:2]
    program["root"]["children"][0]["scope_id"] = "program"
    program["root"]["children"][1]["scope_id"] = "program"
    evidence = EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:forced",
            "version": "1",
            "student_id": "student:1",
            "items": [
                {
                    "evidence_id": "attempt:flexible",
                    "course_id": "DEMO:CSE:151B",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                },
                {
                    "evidence_id": "attempt:general",
                    "course_id": "DEMO:PHIL:174",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                },
            ],
        }
    )
    baseline = solve_program(program, evidence, backend="exhaustive")
    assert baseline.status == OutcomeStatus.SATISFIED
    exceptions = ExceptionSetVersion.model_validate(
        {
            "exception_set_id": "exceptions:forced",
            "version": "1",
            "exceptions": [
                {
                    "kind": "forced_assignment",
                    "exception_id": "exception:force-flexible-minor",
                    "evidence_id": "attempt:flexible",
                    "target_requirement_id": "minor-elective",
                }
            ],
        }
    )
    forced = solve_program(program, evidence, exceptions=exceptions, backend="exhaustive")
    assert forced.run.problem.forced_assignments[0].requirement_id == "minor-elective"
    assert forced.status == OutcomeStatus.UNSATISFIED
    assert forced.run.validation.valid
    assert forced.run.problem.forced_assignments[0] in forced.run.solution_set.primary.assignments


def test_discouraged_overlap_objective_preserves_nonshared_alternative():
    from reqgraph.policies import OverlapMode

    evidence = EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:discouraged",
            "version": "1",
            "student_id": "student:1",
            "items": [
                {
                    "evidence_id": "attempt:flexible",
                    "course_id": "DEMO:CSE:151B",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                },
                {
                    "evidence_id": "attempt:general",
                    "course_id": "DEMO:PHIL:174",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                },
            ],
        }
    )
    policy = AcademicPolicySet(
        overlap_rules=(
            OverlapRule(
                rule_id="discouraged-overlap",
                left_scope_id="major",
                right_scope_id="minor",
                mode=OverlapMode.DISCOURAGED,
                penalty_per_shared=5,
            ),
        )
    )
    result = run_audit(overlap_program(), evidence, policy, backend="exhaustive")
    selected = {(item.evidence_id, item.requirement_id) for item in result.certificate.assignments}
    assert ("canonical:DEMO:PHIL:174", "minor-elective") in selected
    assert result.contribution_ledger.overlap_observations[0].count == 0
    assert result.certificate.root_outcome.status == OutcomeStatus.SATISFIED
