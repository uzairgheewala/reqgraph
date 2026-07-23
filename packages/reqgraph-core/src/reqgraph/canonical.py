from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic import BaseModel


def to_canonical_data(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return to_canonical_data(value.model_dump(mode="python", exclude_none=True))
    if isinstance(value, dict):
        return {str(k): to_canonical_data(value[k]) for k in sorted(value, key=str)}
    if isinstance(value, (list, tuple)):
        return [to_canonical_data(item) for item in value]
    if isinstance(value, (set, frozenset)):
        items = [to_canonical_data(item) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, sort_keys=True, separators=(",", ":")))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(
        to_canonical_data(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def semantic_fingerprint(value: Any, prefix: str = "sha256") -> str:
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
    return f"{prefix}:{digest}"
