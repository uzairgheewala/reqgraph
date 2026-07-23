from __future__ import annotations

from datetime import date

from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, Severity
from reqgraph.evidence import CourseAttempt, EvidenceSnapshot
from reqgraph.policies import AcademicPolicySet, OverlapMode, OverlapRule
from reqgraph.requirements import (
    AllOfNode,
    AnyOfNode,
    AtLeastNode,
    CourseCountNode,
    CourseGroup,
    CourseGroupNode,
    EvidenceConstraints,
    CourseVersion,
    RequirementNode,
    RequirementProgramVersion,
)
from reqgraph.temporal import TemporalContext
from reqgraph_scenarios.models import (
    ConstructionMode,
    MaterializedScenario,
    ScenarioSpec,
    SemanticKernel,
    WorldSpec,
)


def _course_id(kernel_id: str, evidence_id: str, explicit: str | None) -> str:
    return explicit or f"kernel:{kernel_id}:course:{evidence_id}"


def _materialize_kernel(kernel: SemanticKernel) -> WorldSpec:
    evidence_course_ids = {
        item.evidence_id: _course_id(kernel.kernel_id, item.evidence_id, item.course_id)
        for item in kernel.evidence
    }
    courses = tuple(
        CourseVersion(
            course_id=evidence_course_ids[item.evidence_id],
            version="1",
            title=item.label or item.evidence_id,
            subject=item.subject,
            number=item.number or str(index + 1),
            units=item.units,
            level=100,
            tags=frozenset({"generated", f"evidence:{item.evidence_id}"}),
            residency=item.residency,
        )
        for index, item in enumerate(kernel.evidence)
    )

    eligible_by_requirement: dict[str, set[str]] = {
        item.requirement_id: set() for item in kernel.requirements
    }
    unknown_by_requirement: dict[str, set[str]] = {
        item.requirement_id: set() for item in kernel.requirements
    }
    for edge in kernel.eligibility:
        if edge.state == "eligible":
            eligible_by_requirement[edge.requirement_id].add(evidence_course_ids[edge.evidence_id])
        elif edge.state == "unknown":
            # Unknown relations are materialized as pending evidence in the candidate group.
            unknown_by_requirement[edge.requirement_id].add(evidence_course_ids[edge.evidence_id])

    groups: list[CourseGroup] = []
    leaves: list[RequirementNode] = []
    for requirement in kernel.requirements:
        group_id = f"kernel:{kernel.kernel_id}:group:{requirement.requirement_id}"
        group_courses = eligible_by_requirement[requirement.requirement_id] | unknown_by_requirement[
            requirement.requirement_id
        ]
        groups.append(
            CourseGroup(
                group_id=group_id,
                label=requirement.label or requirement.requirement_id,
                course_ids=frozenset(group_courses),
            )
        )
        selector = CourseGroupNode(
            node_id=f"selector:{requirement.requirement_id}",
            group_id=group_id,
            scope_id=requirement.scope_id,
            consumption_dimension=requirement.consumption_dimension,
            constraints=(
                EvidenceConstraints(minimum_grade="C")
                if unknown_by_requirement[requirement.requirement_id]
                else EvidenceConstraints()
            ),
        )
        leaves.append(
            CourseCountNode(
                node_id=requirement.requirement_id,
                label=requirement.label or requirement.requirement_id,
                count=requirement.demand,
                selector=selector,
                distinct_by=requirement.distinct_by,
                scope_id=requirement.scope_id,
                consumption_dimension=requirement.consumption_dimension,
                priority_weight=requirement.priority_weight,
            )
        )

    if kernel.root_kind == "all_of":
        root: RequirementNode = AllOfNode(
            node_id=f"root:{kernel.kernel_id}",
            label=kernel.title,
            children=tuple(leaves),
        )
    elif kernel.root_kind == "any_of":
        root = AnyOfNode(
            node_id=f"root:{kernel.kernel_id}",
            label=kernel.title,
            children=tuple(leaves),
        )
    else:
        root = AtLeastNode(
            node_id=f"root:{kernel.kernel_id}",
            label=kernel.title,
            count=kernel.root_count or 0,
            children=tuple(leaves),
        )

    program = RequirementProgramVersion(
        program_id=f"scenario:{kernel.kernel_id}",
        version="1",
        title=kernel.title,
        catalog_id=f"catalog:{kernel.kernel_id}",
        courses=courses,
        groups=tuple(groups),
        root=root,
    )
    unknown_evidence_ids = {
        edge.evidence_id for edge in kernel.eligibility if edge.state == "unknown"
    }
    evidence = EvidenceSnapshot(
        snapshot_id=f"snapshot:{kernel.kernel_id}",
        version="1",
        student_id="scenario-student",
        items=tuple(
            CourseAttempt(
                evidence_id=item.evidence_id,
                course_id=evidence_course_ids[item.evidence_id],
                course_version="1",
                status=item.status,
                grade=(None if item.evidence_id in unknown_evidence_ids else item.grade),
                units_earned=item.units,
                source_system="scenario-kernel",
                origin=item.origin,
                residency=item.residency,
            )
            for item in kernel.evidence
        ),
    )
    overlap_rules = tuple(
        OverlapRule(
            rule_id=f"kernel:{kernel.kernel_id}:overlap:{index + 1}",
            left_scope_id=item.left_scope_id,
            right_scope_id=item.right_scope_id,
            mode=OverlapMode(item.mode),
            max_shared=item.max_shared,
        )
        for index, item in enumerate(kernel.overlaps)
    )
    policies = AcademicPolicySet(
        policy_id=f"policy:{kernel.kernel_id}",
        version="1",
        overlap_rules=overlap_rules,
    )
    return WorldSpec(
        program=program,
        evidence=evidence,
        policies=policies,
        context=TemporalContext(as_of=date.today()),
    )


def materialize_scenario(scenario: ScenarioSpec) -> MaterializedScenario:
    diagnostics: list[Diagnostic] = []
    if scenario.construction.mode == ConstructionMode.EXPLICIT:
        assert scenario.construction.world is not None
        world = scenario.construction.world
        kernel = None
    else:
        assert scenario.construction.kernel is not None
        kernel = scenario.construction.kernel
        world = _materialize_kernel(kernel)
        if any(edge.state == "ineligible" for edge in kernel.eligibility):
            diagnostics.append(
                Diagnostic(
                    code="SCN-I001",
                    severity=Severity.INFO,
                    message=(
                        "Explicit ineligible kernel relations are retained as scenario metadata; "
                        "the materialized academic world omits those candidate edges."
                    ),
                )
            )
    fingerprint = semantic_fingerprint(
        {
            "scenario_id": scenario.scenario_id,
            "version": scenario.version,
            "world": world,
            "kernel": kernel,
        }
    )
    return MaterializedScenario(
        scenario_id=scenario.scenario_id,
        world=world,
        source_kernel=kernel,
        diagnostics=tuple(diagnostics),
        semantic_fingerprint=fingerprint,
    )
