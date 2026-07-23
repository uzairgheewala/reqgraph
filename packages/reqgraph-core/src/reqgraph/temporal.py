from __future__ import annotations

from datetime import date
from typing import Generic, Literal, TypeVar

from pydantic import Field, model_validator

from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import Diagnostic, FrozenModel, SemanticId, Severity, VersionId


class EffectiveInterval(FrozenModel):
    valid_from: date | None = None
    valid_until: date | None = None

    @model_validator(mode="after")
    def validate_order(self) -> "EffectiveInterval":
        if (
            self.valid_from is not None
            and self.valid_until is not None
            and self.valid_from > self.valid_until
        ):
            raise ValueError("valid_from must be <= valid_until")
        return self

    def contains(self, value: date) -> bool:
        if self.valid_from is not None and value < self.valid_from:
            return False
        if self.valid_until is not None and value > self.valid_until:
            return False
        return True

    def overlaps(self, other: "EffectiveInterval") -> bool:
        left_start = self.valid_from or date.min
        left_end = self.valid_until or date.max
        right_start = other.valid_from or date.min
        right_end = other.valid_until or date.max
        return left_start <= right_end and right_start <= left_end


class TemporalContext(FrozenModel):
    schema_version: Literal["temporal-context.v1"] = "temporal-context.v1"
    as_of: date = Field(default_factory=date.today)
    requested_catalog_id: SemanticId | None = None
    requested_program_version: VersionId | None = None
    replay_certificate_id: str | None = None


T = TypeVar("T")


class VersionedSelection(FrozenModel, Generic[T]):
    schema_version: Literal["versioned-selection.v1"] = "versioned-selection.v1"
    selected_id: str | None = None
    selected_version: str | None = None
    selected: T | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    semantic_fingerprint: str


def select_effective_version(
    values: tuple[T, ...] | list[T],
    context: TemporalContext,
    *,
    id_attribute: str,
    version_attribute: str = "version",
    interval_attribute: str = "effective_interval",
    requested_id: str | None = None,
    requested_version: str | None = None,
) -> VersionedSelection[T]:
    diagnostics: list[Diagnostic] = []
    candidates: list[T] = []
    for item in values:
        item_id = str(getattr(item, id_attribute))
        item_version = str(getattr(item, version_attribute))
        interval = getattr(item, interval_attribute, None)
        if requested_id is not None and item_id != requested_id:
            continue
        if requested_version is not None and item_version != requested_version:
            continue
        if interval is not None and not interval.contains(context.as_of):
            continue
        candidates.append(item)

    selected: T | None = None
    if not candidates:
        diagnostics.append(
            Diagnostic(
                code="VER-E001",
                severity=Severity.ERROR,
                message="No version is effective for the requested temporal context.",
                details={
                    "as_of": context.as_of.isoformat(),
                    "requested_id": requested_id,
                    "requested_version": requested_version,
                },
            )
        )
    elif len(candidates) > 1:
        candidates.sort(
            key=lambda item: (
                getattr(item, interval_attribute, None).valid_from
                if getattr(item, interval_attribute, None) is not None
                and getattr(item, interval_attribute, None).valid_from is not None
                else date.min,
                str(getattr(item, version_attribute)),
            ),
            reverse=True,
        )
        selected = candidates[0]
        diagnostics.append(
            Diagnostic(
                code="VER-W001",
                severity=Severity.WARNING,
                message=(
                    "Multiple versions are effective for the requested date; the latest "
                    "effective version was selected deterministically."
                ),
                entity_refs=tuple(
                    f"{getattr(item, id_attribute)}:{getattr(item, version_attribute)}"
                    for item in candidates
                ),
            )
        )
    else:
        selected = candidates[0]

    payload = {
        "context": context,
        "requested_id": requested_id,
        "requested_version": requested_version,
        "selected": selected,
        "diagnostics": diagnostics,
    }
    return VersionedSelection[T](
        selected_id=str(getattr(selected, id_attribute)) if selected is not None else None,
        selected_version=(
            str(getattr(selected, version_attribute)) if selected is not None else None
        ),
        selected=selected,
        diagnostics=tuple(diagnostics),
        semantic_fingerprint=semantic_fingerprint(payload),
    )


def effective_interval_diagnostic(
    interval: EffectiveInterval,
    context: TemporalContext,
    *,
    code: str,
    entity_type: str,
    entity_id: str,
) -> Diagnostic | None:
    """Return a structured applicability error when a version is not effective."""
    if interval.contains(context.as_of):
        return None
    return Diagnostic(
        code=code,
        severity=Severity.ERROR,
        message=f"{entity_type} is not effective for the requested audit date.",
        entity_refs=(entity_id,),
        details={
            "as_of": context.as_of.isoformat(),
            "valid_from": interval.valid_from.isoformat() if interval.valid_from else None,
            "valid_until": interval.valid_until.isoformat() if interval.valid_until else None,
        },
    )
