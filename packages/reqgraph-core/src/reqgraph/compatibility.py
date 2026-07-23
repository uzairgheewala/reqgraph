from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from reqgraph.canonical import semantic_fingerprint
from reqgraph.common import FrozenModel
from reqgraph.version import __version__


class CompatibilityImpact(StrEnum):
    ADDITIVE = "additive"
    BREAKING = "breaking"
    INFORMATIONAL = "informational"


class SchemaChange(FrozenModel):
    schema_name: str
    path: str
    impact: CompatibilityImpact
    code: str
    message: str
    before: Any = None
    after: Any = None


class CompatibilityManifest(FrozenModel):
    schema_version: Literal["compatibility-manifest.v1"] = "compatibility-manifest.v1"
    package_version: str
    schema_fingerprints: dict[str, str]
    public_schemas: tuple[str, ...]
    semantic_fingerprint: str


class SchemaCompatibilityReport(FrozenModel):
    schema_version: Literal["schema-compatibility-report.v1"] = "schema-compatibility-report.v1"
    baseline_version: str | None = None
    candidate_version: str | None = None
    compatible: bool
    changes: tuple[SchemaChange, ...]
    breaking_count: int = Field(ge=0)
    additive_count: int = Field(ge=0)
    semantic_fingerprint: str


def build_compatibility_manifest(
    registry: dict[str, dict[str, Any]],
    *,
    package_version: str = __version__,
) -> CompatibilityManifest:
    fingerprints = {name: semantic_fingerprint(schema) for name, schema in sorted(registry.items())}
    payload = {"package_version": package_version, "schema_fingerprints": fingerprints}
    return CompatibilityManifest(
        package_version=package_version,
        schema_fingerprints=fingerprints,
        public_schemas=tuple(sorted(registry)),
        semantic_fingerprint=semantic_fingerprint(payload),
    )


def _change(
    schema_name: str,
    path: str,
    impact: CompatibilityImpact,
    code: str,
    message: str,
    before: Any = None,
    after: Any = None,
) -> SchemaChange:
    return SchemaChange(
        schema_name=schema_name,
        path=path or "/",
        impact=impact,
        code=code,
        message=message,
        before=before,
        after=after,
    )


def _compare_schema_node(
    schema_name: str,
    before: Any,
    after: Any,
    path: str,
    changes: list[SchemaChange],
) -> None:
    if not isinstance(before, dict) or not isinstance(after, dict):
        if before != after:
            changes.append(
                _change(
                    schema_name,
                    path,
                    CompatibilityImpact.BREAKING,
                    "SCHEMA_VALUE_CHANGED",
                    "A schema constraint changed.",
                    before,
                    after,
                )
            )
        return

    before_types = before.get("type")
    after_types = after.get("type")
    if before_types != after_types:
        if before_types is None and after_types is not None:
            impact = CompatibilityImpact.BREAKING
        elif before_types is not None and after_types is None:
            impact = CompatibilityImpact.ADDITIVE
        else:
            impact = CompatibilityImpact.BREAKING
        changes.append(
            _change(
                schema_name,
                f"{path}/type",
                impact,
                "SCHEMA_TYPE_CHANGED",
                "The accepted JSON type changed.",
                before_types,
                after_types,
            )
        )

    for keyword, code in (("$ref", "SCHEMA_REFERENCE_CHANGED"), ("const", "SCHEMA_CONST_CHANGED")):
        if before.get(keyword) != after.get(keyword) and keyword in before:
            changes.append(
                _change(
                    schema_name,
                    f"{path}/{keyword}",
                    CompatibilityImpact.BREAKING,
                    code,
                    f"The {keyword} constraint changed.",
                    before.get(keyword),
                    after.get(keyword),
                )
            )

    for keyword, code in (("pattern", "SCHEMA_PATTERN_CHANGED"), ("format", "SCHEMA_FORMAT_CHANGED")):
        if before.get(keyword) != after.get(keyword) and keyword in before:
            changes.append(
                _change(
                    schema_name,
                    f"{path}/{keyword}",
                    CompatibilityImpact.BREAKING,
                    code,
                    f"The {keyword} constraint changed and may reject previously valid values.",
                    before.get(keyword),
                    after.get(keyword),
                )
            )

    before_enum = set(before.get("enum", []))
    after_enum = set(after.get("enum", []))
    removed_enum = sorted(before_enum - after_enum, key=str)
    added_enum = sorted(after_enum - before_enum, key=str)
    if removed_enum:
        changes.append(
            _change(
                schema_name,
                f"{path}/enum",
                CompatibilityImpact.BREAKING,
                "SCHEMA_ENUM_VALUES_REMOVED",
                "Previously accepted enum values were removed.",
                removed_enum,
                None,
            )
        )
    if added_enum:
        changes.append(
            _change(
                schema_name,
                f"{path}/enum",
                CompatibilityImpact.ADDITIVE,
                "SCHEMA_ENUM_VALUES_ADDED",
                "New enum values are accepted.",
                None,
                added_enum,
            )
        )

    before_required = set(before.get("required", []))
    after_required = set(after.get("required", []))
    added_required = sorted(after_required - before_required)
    removed_required = sorted(before_required - after_required)
    if added_required:
        changes.append(
            _change(
                schema_name,
                f"{path}/required",
                CompatibilityImpact.BREAKING,
                "SCHEMA_REQUIRED_FIELDS_ADDED",
                "New required properties were added.",
                None,
                added_required,
            )
        )
    if removed_required:
        changes.append(
            _change(
                schema_name,
                f"{path}/required",
                CompatibilityImpact.ADDITIVE,
                "SCHEMA_REQUIRED_FIELDS_REMOVED",
                "Previously required properties became optional.",
                removed_required,
                None,
            )
        )

    before_properties = before.get("properties", {})
    after_properties = after.get("properties", {})
    if isinstance(before_properties, dict) and isinstance(after_properties, dict):
        for name in sorted(set(before_properties) - set(after_properties)):
            changes.append(
                _change(
                    schema_name,
                    f"{path}/properties/{name}",
                    CompatibilityImpact.BREAKING,
                    "SCHEMA_PROPERTY_REMOVED",
                    "A public property was removed.",
                    before_properties[name],
                    None,
                )
            )
        for name in sorted(set(after_properties) - set(before_properties)):
            impact = (
                CompatibilityImpact.BREAKING
                if name in after_required
                else CompatibilityImpact.ADDITIVE
            )
            changes.append(
                _change(
                    schema_name,
                    f"{path}/properties/{name}",
                    impact,
                    "SCHEMA_PROPERTY_ADDED",
                    "A public property was added.",
                    None,
                    after_properties[name],
                )
            )
        for name in sorted(set(before_properties) & set(after_properties)):
            _compare_schema_node(
                schema_name,
                before_properties[name],
                after_properties[name],
                f"{path}/properties/{name}",
                changes,
            )

    for definitions_keyword in ("$defs", "definitions"):
        before_definitions = before.get(definitions_keyword, {})
        after_definitions = after.get(definitions_keyword, {})
        if not isinstance(before_definitions, dict) or not isinstance(after_definitions, dict):
            continue
        for name in sorted(set(before_definitions) - set(after_definitions)):
            changes.append(
                _change(
                    schema_name,
                    f"{path}/{definitions_keyword}/{name}",
                    CompatibilityImpact.BREAKING,
                    "SCHEMA_DEFINITION_REMOVED",
                    "A referenced schema definition was removed.",
                    before_definitions[name],
                    None,
                )
            )
        for name in sorted(set(after_definitions) - set(before_definitions)):
            changes.append(
                _change(
                    schema_name,
                    f"{path}/{definitions_keyword}/{name}",
                    CompatibilityImpact.ADDITIVE,
                    "SCHEMA_DEFINITION_ADDED",
                    "A schema definition was added.",
                    None,
                    after_definitions[name],
                )
            )
        for name in sorted(set(before_definitions) & set(after_definitions)):
            _compare_schema_node(
                schema_name,
                before_definitions[name],
                after_definitions[name],
                f"{path}/{definitions_keyword}/{name}",
                changes,
            )

    if "items" in before and "items" not in after:
        changes.append(
            _change(
                schema_name,
                f"{path}/items",
                CompatibilityImpact.ADDITIVE,
                "SCHEMA_ITEMS_CONSTRAINT_REMOVED",
                "The array item constraint was removed.",
                before["items"],
                None,
            )
        )
    elif "items" not in before and "items" in after:
        changes.append(
            _change(
                schema_name,
                f"{path}/items",
                CompatibilityImpact.BREAKING,
                "SCHEMA_ITEMS_CONSTRAINT_ADDED",
                "An array item constraint was added.",
                None,
                after["items"],
            )
        )
    elif "items" in before and "items" in after:
        _compare_schema_node(schema_name, before["items"], after["items"], f"{path}/items", changes)

    for keyword, stricter_when in (
        ("minimum", "higher"),
        ("exclusiveMinimum", "higher"),
        ("minLength", "higher"),
        ("minItems", "higher"),
        ("minProperties", "higher"),
        ("maximum", "lower"),
        ("exclusiveMaximum", "lower"),
        ("maxLength", "lower"),
        ("maxItems", "lower"),
        ("maxProperties", "lower"),
    ):
        old_present = keyword in before
        new_present = keyword in after
        if not old_present and not new_present:
            continue
        if old_present and not new_present:
            changes.append(
                _change(
                    schema_name,
                    f"{path}/{keyword}",
                    CompatibilityImpact.ADDITIVE,
                    "SCHEMA_BOUND_REMOVED",
                    f"The {keyword} constraint was removed.",
                    before[keyword],
                    None,
                )
            )
            continue
        if not old_present and new_present:
            changes.append(
                _change(
                    schema_name,
                    f"{path}/{keyword}",
                    CompatibilityImpact.BREAKING,
                    "SCHEMA_BOUND_ADDED",
                    f"A new {keyword} constraint was added.",
                    None,
                    after[keyword],
                )
            )
            continue
        if before[keyword] == after[keyword]:
            continue
        old = before[keyword]
        new = after[keyword]
        stricter = (new > old) if stricter_when == "higher" else (new < old)
        changes.append(
            _change(
                schema_name,
                f"{path}/{keyword}",
                CompatibilityImpact.BREAKING if stricter else CompatibilityImpact.ADDITIVE,
                "SCHEMA_BOUND_CHANGED",
                f"The {keyword} constraint changed.",
                old,
                new,
            )
        )

    before_additional = before.get("additionalProperties")
    after_additional = after.get("additionalProperties")
    if before_additional is not False and after_additional is False:
        changes.append(
            _change(
                schema_name,
                f"{path}/additionalProperties",
                CompatibilityImpact.BREAKING,
                "SCHEMA_ADDITIONAL_PROPERTIES_FORBIDDEN",
                "Additional object properties are no longer accepted.",
                before_additional,
                after_additional,
            )
        )
    elif before_additional is False and after_additional is not False:
        changes.append(
            _change(
                schema_name,
                f"{path}/additionalProperties",
                CompatibilityImpact.ADDITIVE,
                "SCHEMA_ADDITIONAL_PROPERTIES_ALLOWED",
                "Additional object properties are now accepted.",
                before_additional,
                after_additional,
            )
        )
    elif isinstance(before_additional, dict) and isinstance(after_additional, dict):
        _compare_schema_node(
            schema_name,
            before_additional,
            after_additional,
            f"{path}/additionalProperties",
            changes,
        )

    for combinator in ("anyOf", "oneOf", "allOf"):
        old_items = before.get(combinator)
        new_items = after.get(combinator)
        if old_items == new_items or old_items is None:
            continue
        if not isinstance(old_items, list) or not isinstance(new_items, list):
            changes.append(
                _change(
                    schema_name,
                    f"{path}/{combinator}",
                    CompatibilityImpact.BREAKING,
                    "SCHEMA_COMBINATOR_CHANGED",
                    f"The {combinator} alternatives changed.",
                    old_items,
                    new_items,
                )
            )
            continue
        old_fingerprints = {semantic_fingerprint(item): item for item in old_items}
        new_fingerprints = {semantic_fingerprint(item): item for item in new_items}
        removed = [old_fingerprints[key] for key in sorted(set(old_fingerprints) - set(new_fingerprints))]
        added = [new_fingerprints[key] for key in sorted(set(new_fingerprints) - set(old_fingerprints))]
        if removed:
            changes.append(
                _change(
                    schema_name,
                    f"{path}/{combinator}",
                    CompatibilityImpact.BREAKING,
                    "SCHEMA_COMBINATOR_ALTERNATIVES_REMOVED",
                    f"Previously accepted {combinator} alternatives were removed or changed.",
                    removed,
                    None,
                )
            )
        if added:
            changes.append(
                _change(
                    schema_name,
                    f"{path}/{combinator}",
                    CompatibilityImpact.ADDITIVE,
                    "SCHEMA_COMBINATOR_ALTERNATIVES_ADDED",
                    f"New {combinator} alternatives were added.",
                    None,
                    added,
                )
            )


def compare_schema_registries(
    baseline: dict[str, dict[str, Any]],
    candidate: dict[str, dict[str, Any]],
    *,
    baseline_version: str | None = None,
    candidate_version: str | None = None,
) -> SchemaCompatibilityReport:
    changes: list[SchemaChange] = []
    for name in sorted(set(baseline) - set(candidate)):
        changes.append(
            _change(
                name,
                "/",
                CompatibilityImpact.BREAKING,
                "PUBLIC_SCHEMA_REMOVED",
                "A public schema was removed from the registry.",
                baseline[name],
                None,
            )
        )
    for name in sorted(set(candidate) - set(baseline)):
        changes.append(
            _change(
                name,
                "/",
                CompatibilityImpact.ADDITIVE,
                "PUBLIC_SCHEMA_ADDED",
                "A new public schema was added to the registry.",
                None,
                candidate[name],
            )
        )
    for name in sorted(set(baseline) & set(candidate)):
        _compare_schema_node(name, baseline[name], candidate[name], "", changes)

    breaking_count = sum(item.impact == CompatibilityImpact.BREAKING for item in changes)
    additive_count = sum(item.impact == CompatibilityImpact.ADDITIVE for item in changes)
    payload = {
        "baseline_version": baseline_version,
        "candidate_version": candidate_version,
        "changes": changes,
    }
    return SchemaCompatibilityReport(
        baseline_version=baseline_version,
        candidate_version=candidate_version,
        compatible=breaking_count == 0,
        changes=tuple(changes),
        breaking_count=breaking_count,
        additive_count=additive_count,
        semantic_fingerprint=semantic_fingerprint(payload),
    )
