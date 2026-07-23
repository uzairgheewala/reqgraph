from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from reqgraph.audit import replay_audit, run_audit, run_versioned_audit
from reqgraph.evidence import EvidenceSnapshot
from reqgraph.exceptions import ExceptionSetVersion
from reqgraph.outcomes import OutcomeStatus
from reqgraph.policies import AcademicPolicySet
from reqgraph.requirements import RequirementProgramVersion
from reqgraph.schemas import schema_registry
from reqgraph.temporal import TemporalContext
from reqgraph.version import SCHEMA_VERSION, __version__

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "realistic"


def load(name: str):
    return yaml.safe_load((EXAMPLES / name).read_text(encoding="utf-8"))


def main() -> None:
    assert __version__ in {"0.4.0", "1.0.0"}
    assert SCHEMA_VERSION in {"milestone-d.v1", "milestone-e.v1"}
    assert len(schema_registry()) >= 26

    program = load("multiscope-program.yaml")
    evidence = EvidenceSnapshot.model_validate(load("multiscope-evidence.yaml"))
    policies = AcademicPolicySet.model_validate(load("multiscope-policies.yaml"))
    exceptions = ExceptionSetVersion.model_validate(load("multiscope-exceptions.yaml"))
    context = TemporalContext.model_validate(load("temporal-context.yaml"))

    prohibited = run_audit(
        program,
        evidence,
        policies,
        context=context,
        backend="exhaustive",
    )
    assert prohibited.status == OutcomeStatus.UNSATISFIED
    assert prohibited.certificate is not None
    assert prohibited.certificate.validation_passed

    permitted = run_audit(
        program,
        evidence,
        policies,
        exceptions=exceptions,
        context=context,
        backend="exhaustive",
    )
    assert permitted.status == OutcomeStatus.SATISFIED
    assert permitted.certificate is not None
    assert permitted.certificate.validation_passed
    assert permitted.contribution_ledger is not None
    assert len(permitted.contribution_ledger.aggregates) == 3
    observation = permitted.contribution_ledger.overlap_observations[0]
    assert observation.count == 1 and observation.limit == 1 and not observation.violated
    assert permitted.explanation_graph is not None
    assert any(item.code == "ROOT_OUTCOME" for item in permitted.explanation_graph.facts)
    assert any(item.code == "EXCEPTION_APPLIED" for item in permitted.explanation_graph.facts)
    assert permitted.projections

    replay = replay_audit(
        permitted.certificate,
        program,
        evidence,
        policies,
        exceptions=exceptions,
        backend="exhaustive",
    )
    assert replay.reproduced

    old = RequirementProgramVersion.model_validate(load("historical-program-2025.yaml"))
    current = RequirementProgramVersion.model_validate(load("historical-program-2026.yaml"))
    historical_evidence = EvidenceSnapshot.model_validate(
        {
            "snapshot_id": "snapshot:historical",
            "version": "1",
            "student_id": "student:demo",
            "items": [
                {
                    "evidence_id": "attempt:old",
                    "course_id": "DEMO:OLD:100",
                    "status": "completed",
                    "grade": "A",
                    "units_earned": 4,
                }
            ],
        }
    )
    selection, historical = run_versioned_audit(
        (old, current),
        historical_evidence,
        context=TemporalContext(as_of=date(2025, 7, 1)),
        backend="exhaustive",
    )
    assert selection.selected_version == "2025"
    assert historical is not None and historical.status == OutcomeStatus.SATISFIED
    print("Milestone C validation passed")


if __name__ == "__main__":
    main()
