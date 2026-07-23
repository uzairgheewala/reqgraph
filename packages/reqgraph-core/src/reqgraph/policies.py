from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field

from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, FrozenModel, ProvenanceRef, SemanticId, Severity, VersionId
from reqgraph.grades import GradePolicy
from reqgraph.temporal import EffectiveInterval, TemporalContext


class RepeatRule(StrEnum):
    HIGHEST_GRADE = "highest_grade"
    LATEST = "latest"
    ALL_ATTEMPTS = "all_attempts"


class OverlapMode(StrEnum):
    PROHIBITED = "prohibited"
    BOUNDED = "bounded"
    ALLOWED = "allowed"
    DISCOURAGED = "discouraged"


class OverlapRule(FrozenModel):
    rule_id: SemanticId
    left_scope_id: SemanticId
    right_scope_id: SemanticId
    consumption_dimension: SemanticId = "exclusive_slot"
    mode: OverlapMode = OverlapMode.PROHIBITED
    max_shared: int = Field(default=0, ge=0)
    penalty_per_shared: int = Field(default=1, ge=0)
    symmetric: bool = True
    effective_interval: EffectiveInterval = EffectiveInterval()
    provenance: tuple[ProvenanceRef, ...] = ()

    def scope_pair(self) -> tuple[str, str]:
        if self.symmetric:
            return tuple(sorted((self.left_scope_id, self.right_scope_id)))
        return self.left_scope_id, self.right_scope_id


class TransferCreditLimit(FrozenModel):
    rule_id: SemanticId
    max_credits: float = Field(ge=0)
    scope_id: SemanticId | None = None
    requirement_id: SemanticId | None = None
    source_origins: frozenset[str] = frozenset({"transfer", "test"})
    effective_interval: EffectiveInterval = EffectiveInterval()
    provenance: tuple[ProvenanceRef, ...] = ()


class PolicyLayer(FrozenModel):
    schema_version: Literal["policy-layer.v1"] = "policy-layer.v1"
    layer_id: SemanticId
    version: VersionId
    priority: int = 0
    scope_id: SemanticId | None = None
    effective_interval: EffectiveInterval = EffectiveInterval()
    repeat_rule: RepeatRule | None = None
    allow_in_progress_provisional: bool | None = None
    enforce_default_minimum_grade: bool | None = None
    grade_policy: GradePolicy | None = None
    overlap_rules: tuple[OverlapRule, ...] = ()
    transfer_credit_limits: tuple[TransferCreditLimit, ...] = ()
    provenance: tuple[ProvenanceRef, ...] = ()


class AcademicPolicySet(FrozenModel):
    schema_version: Literal["academic-policy-set.v1"] = "academic-policy-set.v1"
    policy_id: SemanticId = "default-academic-policy"
    version: VersionId = "1"
    effective_interval: EffectiveInterval = EffectiveInterval()
    repeat_rule: RepeatRule = RepeatRule.HIGHEST_GRADE
    allow_in_progress_provisional: bool = True
    enforce_default_minimum_grade: bool = False
    grade_policy: GradePolicy = GradePolicy()
    overlap_rules: tuple[OverlapRule, ...] = ()
    transfer_credit_limits: tuple[TransferCreditLimit, ...] = ()
    source_layer_ids: tuple[SemanticId, ...] = ()
    provenance: tuple[ProvenanceRef, ...] = ()


class PolicyStack(FrozenModel):
    schema_version: Literal["policy-stack.v1"] = "policy-stack.v1"
    stack_id: SemanticId
    version: VersionId
    layers: tuple[PolicyLayer, ...]


class PolicyResolution(FrozenModel):
    schema_version: Literal["policy-resolution.v1"] = "policy-resolution.v1"
    context: TemporalContext
    effective_policy: AcademicPolicySet
    active_layer_ids: tuple[SemanticId, ...]
    ignored_layer_ids: tuple[SemanticId, ...]
    field_sources: dict[str, SemanticId]
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str


def resolve_policy_stack(
    stack: PolicyStack | None,
    context: TemporalContext | None = None,
    fallback: AcademicPolicySet | None = None,
) -> PolicyResolution:
    context = context or TemporalContext()
    base = fallback or AcademicPolicySet()
    diagnostics: list[Diagnostic] = []
    if not base.effective_interval.contains(context.as_of):
        diagnostics.append(
            Diagnostic(
                code="POL-W002",
                severity=Severity.WARNING,
                message=(
                    "The supplied base policy set is not effective for the audit date; "
                    "the neutral default policy was used instead."
                ),
                entity_refs=(base.policy_id,),
                details={"as_of": context.as_of.isoformat()},
            )
        )
        base = AcademicPolicySet()
    if stack is None:
        return PolicyResolution(
            context=context,
            effective_policy=base,
            active_layer_ids=(),
            ignored_layer_ids=(),
            field_sources={},
            diagnostics=tuple(diagnostics),
            semantic_fingerprint=semantic_fingerprint(
                {"context": context, "effective_policy": base, "diagnostics": diagnostics}
            ),
        )

    active = [layer for layer in stack.layers if layer.effective_interval.contains(context.as_of)]
    ignored = [layer for layer in stack.layers if layer not in active]
    active.sort(key=lambda item: (item.priority, item.layer_id))

    repeat_rule = base.repeat_rule
    allow_provisional = base.allow_in_progress_provisional
    enforce_default = base.enforce_default_minimum_grade
    grade_policy = base.grade_policy
    overlap_by_id = {rule.rule_id: rule for rule in base.overlap_rules}
    transfer_by_id = {rule.rule_id: rule for rule in base.transfer_credit_limits}
    field_sources: dict[str, str] = {}

    for layer in active:
        if layer.repeat_rule is not None:
            repeat_rule = layer.repeat_rule
            field_sources["repeat_rule"] = layer.layer_id
        if layer.allow_in_progress_provisional is not None:
            allow_provisional = layer.allow_in_progress_provisional
            field_sources["allow_in_progress_provisional"] = layer.layer_id
        if layer.enforce_default_minimum_grade is not None:
            enforce_default = layer.enforce_default_minimum_grade
            field_sources["enforce_default_minimum_grade"] = layer.layer_id
        if layer.grade_policy is not None:
            grade_policy = layer.grade_policy
            field_sources["grade_policy"] = layer.layer_id
        for rule in layer.overlap_rules:
            if rule.effective_interval.contains(context.as_of):
                overlap_by_id[rule.rule_id] = rule
        for rule in layer.transfer_credit_limits:
            if rule.effective_interval.contains(context.as_of):
                transfer_by_id[rule.rule_id] = rule

    effective = AcademicPolicySet(
        policy_id=stack.stack_id,
        version=stack.version,
        repeat_rule=repeat_rule,
        allow_in_progress_provisional=allow_provisional,
        enforce_default_minimum_grade=enforce_default,
        grade_policy=grade_policy,
        overlap_rules=tuple(overlap_by_id[key] for key in sorted(overlap_by_id)),
        transfer_credit_limits=tuple(transfer_by_id[key] for key in sorted(transfer_by_id)),
        source_layer_ids=tuple(layer.layer_id for layer in active),
        provenance=tuple(ref for layer in active for ref in layer.provenance),
    )
    duplicate_priorities = {
        priority
        for priority in {layer.priority for layer in active}
        if sum(item.priority == priority for item in active) > 1
    }
    if duplicate_priorities:
        diagnostics.append(
            Diagnostic(
                code="POL-I001",
                severity=Severity.INFO,
                message=(
                    "Policy layers share priorities; stable layer IDs were used as the "
                    "deterministic secondary precedence key."
                ),
                details={"priorities": sorted(duplicate_priorities)},
            )
        )

    payload = {
        "stack": stack,
        "context": context,
        "effective": effective,
        "active": [item.layer_id for item in active],
        "ignored": [item.layer_id for item in ignored],
        "sources": field_sources,
    }
    return PolicyResolution(
        context=context,
        effective_policy=effective,
        active_layer_ids=tuple(item.layer_id for item in active),
        ignored_layer_ids=tuple(item.layer_id for item in ignored),
        field_sources=field_sources,
        diagnostics=tuple(diagnostics),
        semantic_fingerprint=semantic_fingerprint(payload),
    )
