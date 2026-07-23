from __future__ import annotations

from enum import StrEnum
from typing import Any, Annotated

from pydantic import BaseModel, ConfigDict, Field

SemanticId = Annotated[str, Field(min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:/-]*$")]
VersionId = Annotated[str, Field(min_length=1)]


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", validate_assignment=True)


class SourcePosition(FrozenModel):
    line: int = Field(ge=1)
    column: int = Field(ge=1)


class SourceSpan(FrozenModel):
    source_name: str = "<memory>"
    start: SourcePosition | None = None
    end: SourcePosition | None = None
    json_path: str | None = None


class ProvenanceRef(FrozenModel):
    kind: str
    ref: str
    description: str | None = None


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class Diagnostic(FrozenModel):
    code: str
    severity: Severity
    message: str
    source: SourceSpan | None = None
    entity_refs: tuple[str, ...] = ()
    details: dict[str, Any] = Field(default_factory=dict)


class ArtifactStatus(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
