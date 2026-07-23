from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from reqgraph.evidence import AttemptStatus, CourseAttempt, EvidenceSnapshot
from reqgraph.exceptions import ExceptionSetVersion, WaiverException
from reqgraph.grades import GradePolicy
from reqgraph.outcomes import OutcomeStatus
from reqgraph.policies import AcademicPolicySet, RepeatRule
from reqgraph.requirements import (
    CourseVersion,
    CreditMinimumNode,
    ExactCourseNode,
    RequirementProgramVersion,
)
from reqgraph.temporal import EffectiveInterval, TemporalContext
from reqgraph_scenarios.models import (
    ConstructionMode,
    ConstructionSpec,
    ExecutionProfile,
    ExpectationContract,
    ExpectedAssignment,
    KernelEligibility,
    KernelEvidence,
    KernelRequirement,
    OracleKind,
    OracleSpec,
    QueryKind,
    ScenarioFamily,
    ScenarioIntent,
    ScenarioQuery,
    ScenarioSpec,
    SemanticKernel,
    WorldSpec,
)


def _kernel_scenario(
    scenario_id: str,
    title: str,
    families: set[ScenarioFamily],
    kernel: SemanticKernel,
    *,
    expected: OutcomeStatus,
    required_assignments: tuple[ExpectedAssignment, ...] = (),
    query: QueryKind = QueryKind.COMPARE_BACKENDS,
    explanation_codes: frozenset[str] = frozenset(),
    required_divergence_codes: frozenset[str] = frozenset(),
) -> ScenarioSpec:
    return ScenarioSpec(
        scenario_id=scenario_id,
        title=title,
        intent=ScenarioIntent(
            families=frozenset(families),
            behaviors_under_test=frozenset({kernel.kernel_id}),
        ),
        construction=ConstructionSpec(mode=ConstructionMode.KERNEL, kernel=kernel),
        query=ScenarioQuery(kind=query),
        execution_profiles=(
            ExecutionProfile(profile_id="greedy", backend="greedy"),
            ExecutionProfile(profile_id="exhaustive", backend="exhaustive"),
            ExecutionProfile(profile_id="matching", backend="matching"),
        ),
        oracle=OracleSpec(
            kinds=frozenset({OracleKind.EXPECTATION, OracleKind.EXHAUSTIVE, OracleKind.DIFFERENTIAL})
        ),
        expectations=ExpectationContract(
            allowed_root_statuses=frozenset({expected}),
            required_assignments=required_assignments,
            require_valid_solution=True,
            required_explanation_codes=explanation_codes,
            required_divergence_codes=required_divergence_codes,
        ),
        tags=frozenset({"builtin", *[family.value for family in families]}),
    )


def _explicit(
    scenario_id: str,
    title: str,
    families: set[ScenarioFamily],
    world: WorldSpec,
    *,
    expected: OutcomeStatus | None = None,
    diagnostic_codes: frozenset[str] = frozenset(),
    query: QueryKind = QueryKind.AUDIT,
    explanation_codes: frozenset[str] = frozenset(),
    require_valid: bool = True,
) -> ScenarioSpec:
    return ScenarioSpec(
        scenario_id=scenario_id,
        title=title,
        intent=ScenarioIntent(families=frozenset(families)),
        construction=ConstructionSpec(mode=ConstructionMode.EXPLICIT, world=world),
        query=ScenarioQuery(kind=query),
        execution_profiles=(ExecutionProfile(profile_id="exhaustive", backend="exhaustive"),),
        oracle=OracleSpec(kinds=frozenset({OracleKind.EXPECTATION, OracleKind.EXHAUSTIVE})),
        expectations=ExpectationContract(
            allowed_root_statuses=frozenset({expected}) if expected is not None else frozenset(),
            require_valid_solution=require_valid,
            required_diagnostic_codes=diagnostic_codes,
            required_explanation_codes=explanation_codes,
        ),
        tags=frozenset({"builtin", *[family.value for family in families]}),
    )


def builtin_corpus() -> tuple[ScenarioSpec, ...]:
    scenarios: list[ScenarioSpec] = []

    disjoint = SemanticKernel(
        kernel_id="REQ-001",
        title="Independent exact requirements",
        requirements=(KernelRequirement(requirement_id="R1"), KernelRequirement(requirement_id="R2")),
        evidence=(KernelEvidence(evidence_id="E1"), KernelEvidence(evidence_id="E2")),
        eligibility=(
            KernelEligibility(evidence_id="E1", requirement_id="R1"),
            KernelEligibility(evidence_id="E2", requirement_id="R2"),
        ),
    )
    scenarios.append(
        _kernel_scenario(
            "REQ-001",
            disjoint.title,
            {ScenarioFamily.REQUIREMENT},
            disjoint,
            expected=OutcomeStatus.SATISFIED,
        )
    )

    rejected = SemanticKernel(
        kernel_id="ELG-001",
        title="Explicitly rejected candidate",
        requirements=(KernelRequirement(requirement_id="R1"),),
        evidence=(KernelEvidence(evidence_id="E1"),),
        eligibility=(KernelEligibility(evidence_id="E1", requirement_id="R1", state="ineligible"),),
    )
    scenarios.append(
        _kernel_scenario(
            "ELG-001",
            rejected.title,
            {ScenarioFamily.ELIGIBILITY},
            rejected,
            expected=OutcomeStatus.UNSATISFIED,
        )
    )

    alternating = SemanticKernel(
        kernel_id="ALC-002",
        title="Alternating-path greedy counterexample",
        requirements=(KernelRequirement(requirement_id="broad"), KernelRequirement(requirement_id="narrow")),
        evidence=(KernelEvidence(evidence_id="flexible", course_id="course:A-flexible"), KernelEvidence(evidence_id="broad-only", course_id="course:Z-broad-only")),
        eligibility=(
            KernelEligibility(evidence_id="flexible", requirement_id="broad"),
            KernelEligibility(evidence_id="flexible", requirement_id="narrow"),
            KernelEligibility(evidence_id="broad-only", requirement_id="broad"),
        ),
    )
    scenarios.append(
        _kernel_scenario(
            "ALC-002",
            alternating.title,
            {ScenarioFamily.ALLOCATION, ScenarioFamily.OBJECTIVE},
            alternating,
            expected=OutcomeStatus.SATISFIED,
            required_assignments=(
                ExpectedAssignment(evidence_id="flexible", requirement_id="narrow"),
                ExpectedAssignment(evidence_id="broad-only", requirement_id="broad"),
            ),
            required_divergence_codes=frozenset({"STATUS_DIVERGENCE"}),
        )
    )

    overlap_kernel = SemanticKernel(
        kernel_id="CON-001",
        title="Scope-aware exclusive consumption",
        requirements=(
            KernelRequirement(requirement_id="major-slot", scope_id="major"),
            KernelRequirement(requirement_id="minor-slot", scope_id="minor"),
        ),
        evidence=(KernelEvidence(evidence_id="shared"), KernelEvidence(evidence_id="minor-only")),
        eligibility=(
            KernelEligibility(evidence_id="shared", requirement_id="major-slot"),
            KernelEligibility(evidence_id="shared", requirement_id="minor-slot"),
            KernelEligibility(evidence_id="minor-only", requirement_id="minor-slot"),
        ),
    )
    scenarios.append(
        _kernel_scenario(
            "CON-001",
            overlap_kernel.title,
            {ScenarioFamily.CONSUMPTION, ScenarioFamily.ALLOCATION},
            overlap_kernel,
            expected=OutcomeStatus.SATISFIED,
        )
    )

    aggregate_program = RequirementProgramVersion(
        program_id="aggregate-program",
        version="1",
        title="Credit aggregate",
        courses=(CourseVersion(course_id="C1", version="1", units=4, subject="GEN", number="101"),),
        root=CreditMinimumNode(node_id="credits", credits=4),
    )
    aggregate_world = WorldSpec(
        program=aggregate_program,
        evidence=EvidenceSnapshot(
            snapshot_id="aggregate-snapshot",
            version="1",
            student_id="student",
            items=(
                CourseAttempt(
                    evidence_id="attempt-C1",
                    course_id="C1",
                    status=AttemptStatus.COMPLETED,
                    grade="A",
                    units_earned=4,
                ),
            ),
        ),
    )
    scenarios.append(
        _explicit(
            "AGG-001",
            "Total-credit threshold",
            {ScenarioFamily.AGGREGATION},
            aggregate_world,
            expected=OutcomeStatus.SATISFIED,
        )
    )

    repeat_program = RequirementProgramVersion(
        program_id="repeat-program",
        version="1",
        title="Repeat resolution",
        courses=(CourseVersion(course_id="C1", version="1", units=4, subject="GEN", number="102"),),
        root=ExactCourseNode(node_id="course", course_id="C1"),
    )
    repeat_world = WorldSpec(
        program=repeat_program,
        evidence=EvidenceSnapshot(
            snapshot_id="repeat-snapshot",
            version="1",
            student_id="student",
            items=(
                CourseAttempt(evidence_id="old", course_id="C1", status="failed", grade="F", units_earned=0, term="FA25"),
                CourseAttempt(evidence_id="new", course_id="C1", status="completed", grade="A", units_earned=4, term="WI26"),
            ),
        ),
        policies=AcademicPolicySet(repeat_rule=RepeatRule.HIGHEST_GRADE),
    )
    scenarios.append(
        _explicit(
            "EVD-001",
            "Failed then passed repeat",
            {ScenarioFamily.EVIDENCE},
            repeat_world,
            expected=OutcomeStatus.SATISFIED,
        )
    )

    policy_program = RequirementProgramVersion(
        program_id="policy-program",
        version="1",
        title="Default grade policy",
        courses=(CourseVersion(course_id="C1", version="1", units=4, subject="GEN", number="103"),),
        root=ExactCourseNode(node_id="course", course_id="C1"),
    )
    policy_world = WorldSpec(
        program=policy_program,
        evidence=EvidenceSnapshot(
            snapshot_id="policy-snapshot",
            version="1",
            student_id="student",
            items=(CourseAttempt(evidence_id="attempt", course_id="C1", status="completed", grade="D", units_earned=4),),
        ),
        policies=AcademicPolicySet(
            enforce_default_minimum_grade=True,
            grade_policy=GradePolicy(default_minimum_grade="C"),
        ),
    )
    scenarios.append(
        _explicit(
            "POL-001",
            "Institution minimum-grade policy",
            {ScenarioFamily.POLICY, ScenarioFamily.ELIGIBILITY},
            policy_world,
            expected=OutcomeStatus.UNSATISFIED,
        )
    )

    exception_program = RequirementProgramVersion(
        program_id="exception-program",
        version="1",
        title="Waiver semantics",
        courses=(CourseVersion(course_id="C1", version="1", units=4, subject="GEN", number="104"),),
        root=ExactCourseNode(node_id="waivable", course_id="C1"),
    )
    exception_world = WorldSpec(
        program=exception_program,
        evidence=EvidenceSnapshot(snapshot_id="exception-snapshot", version="1", student_id="student", items=()),
        exceptions=ExceptionSetVersion(
            exception_set_id="waiver-set",
            version="1",
            exceptions=(WaiverException(exception_id="waive-course", target_requirement_id="waivable"),),
        ),
    )
    scenarios.append(
        _explicit(
            "EXC-001",
            "Requirement waiver",
            {ScenarioFamily.EXCEPTION, ScenarioFamily.EXPLANATION},
            exception_world,
            expected=OutcomeStatus.SATISFIED,
            explanation_codes=frozenset({"EXCEPTION_APPLIED"}),
        )
    )

    expired_program = RequirementProgramVersion(
        program_id="expired-program",
        version="1",
        title="Expired catalog",
        effective_interval=EffectiveInterval(valid_until=date(2025, 12, 31)),
        courses=(CourseVersion(course_id="C1", version="1", units=4, subject="GEN", number="105"),),
        root=ExactCourseNode(node_id="course", course_id="C1"),
    )
    expired_world = WorldSpec(
        program=expired_program,
        evidence=EvidenceSnapshot(snapshot_id="expired-snapshot", version="1", student_id="student", items=()),
        context=TemporalContext(as_of=date(2026, 7, 23)),
    )
    scenarios.append(
        _explicit(
            "VER-001",
            "Program outside effective interval",
            {ScenarioFamily.VERSIONING},
            expired_world,
            diagnostic_codes=frozenset({"VER-E003"}),
            require_valid=False,
        )
    )

    unknown = SemanticKernel(
        kernel_id="UNK-001",
        title="Pending candidate creates indeterminate result",
        requirements=(KernelRequirement(requirement_id="R1"),),
        evidence=(KernelEvidence(evidence_id="E1", status=AttemptStatus.PENDING, grade=None),),
        eligibility=(KernelEligibility(evidence_id="E1", requirement_id="R1", state="unknown"),),
    )
    scenarios.append(
        _kernel_scenario(
            "UNK-001",
            unknown.title,
            {ScenarioFamily.UNCERTAINTY, ScenarioFamily.ELIGIBILITY},
            unknown,
            expected=OutcomeStatus.INDETERMINATE,
        )
    )

    symmetric = SemanticKernel(
        kernel_id="OBJ-001",
        title="Equivalent optimal allocations",
        requirements=(KernelRequirement(requirement_id="R1"), KernelRequirement(requirement_id="R2")),
        evidence=(KernelEvidence(evidence_id="E1"), KernelEvidence(evidence_id="E2")),
        eligibility=tuple(
            KernelEligibility(evidence_id=evidence_id, requirement_id=requirement_id)
            for evidence_id in ("E1", "E2")
            for requirement_id in ("R1", "R2")
        ),
    )
    scenarios.append(
        _kernel_scenario(
            "OBJ-001",
            symmetric.title,
            {ScenarioFamily.OBJECTIVE, ScenarioFamily.ALLOCATION},
            symmetric,
            expected=OutcomeStatus.SATISFIED,
        )
    )

    explanation_kernel = SemanticKernel(
        kernel_id="EXP-001",
        title="Selected and unselected eligible evidence",
        requirements=(KernelRequirement(requirement_id="R1"),),
        evidence=(KernelEvidence(evidence_id="E1"), KernelEvidence(evidence_id="E2")),
        eligibility=(
            KernelEligibility(evidence_id="E1", requirement_id="R1"),
            KernelEligibility(evidence_id="E2", requirement_id="R1"),
        ),
    )
    scenarios.append(
        _kernel_scenario(
            "EXP-001",
            explanation_kernel.title,
            {ScenarioFamily.EXPLANATION, ScenarioFamily.OBJECTIVE},
            explanation_kernel,
            expected=OutcomeStatus.SATISFIED,
            query=QueryKind.AUDIT,
            explanation_codes=frozenset({"ASSIGNMENT_SELECTED", "ELIGIBLE_NOT_SELECTED"}),
        )
    )
    return tuple(scenarios)


def load_corpus(path: Path) -> tuple[ScenarioSpec, ...]:
    scenarios: list[ScenarioSpec] = []
    for target in sorted(path.glob("*.yaml")):
        scenarios.append(ScenarioSpec.model_validate(yaml.safe_load(target.read_text(encoding="utf-8"))))
    return tuple(scenarios)


def export_builtin_corpus(path: Path) -> tuple[Path, ...]:
    path.mkdir(parents=True, exist_ok=True)
    written = []
    for scenario in builtin_corpus():
        target = path / f"{scenario.scenario_id}.yaml"
        target.write_text(
            yaml.safe_dump(
                scenario.model_dump(mode="json", exclude_none=True),
                sort_keys=False,
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
        written.append(target)
    return tuple(written)
