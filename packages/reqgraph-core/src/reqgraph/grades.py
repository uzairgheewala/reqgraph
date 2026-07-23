from __future__ import annotations

from pydantic import Field

from reqgraph.common import FrozenModel

DEFAULT_GRADE_POINTS: dict[str, float] = {
    "A+": 4.0,
    "A": 4.0,
    "A-": 3.7,
    "B+": 3.3,
    "B": 3.0,
    "B-": 2.7,
    "C+": 2.3,
    "C": 2.0,
    "C-": 1.7,
    "D": 1.0,
    "F": 0.0,
    "P": 2.0,
    "NP": 0.0,
}


class GradePolicy(FrozenModel):
    policy_id: str = "default-us-letter-grades.v1"
    points: dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_GRADE_POINTS))
    default_minimum_grade: str = "D"
    unknown_grade_is_indeterminate: bool = True

    def compare(self, grade: str, minimum: str) -> bool | None:
        actual = self.points.get(grade.upper())
        required = self.points.get(minimum.upper())
        if actual is None or required is None:
            return None
        return actual >= required

    def score(self, grade: str | None) -> float | None:
        if grade is None:
            return None
        return self.points.get(grade.upper())
