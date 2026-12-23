"""Recalculate published metrics from trial records independently of the renderer."""

from __future__ import annotations

import hashlib
import json
import math
import os
import runpy
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from reqgraph.canonical import canonical_json

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "benchmarks/run_fault_benchmark.py"
RESULT = "fault_injection_results.json"
Row = dict[str, Any]


def test_quick_offline(tmp_path: Path) -> None:
    published = [ROOT / "README.md", ROOT / "BENCHMARKS.md", ROOT / "benchmarks" / RESULT]
    before = [p.stat().st_mtime_ns for p in published]
    flags = 0
    startup = None
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
    env = {**os.environ, **dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(tmp_path))}
    subprocess.run(
        [sys.executable, str(SCRIPT), "--quick", "--output-dir", str(tmp_path)],
        cwd=tmp_path,
        env=env,
        check=True,
        timeout=240,
        stdin=subprocess.DEVNULL,
        creationflags=flags,
        startupinfo=startup,
    )
    assert before == [p.stat().st_mtime_ns for p in published]
    assert not list(tmp_path.rglob("*.sqlite3*"))
    data = json.loads((tmp_path / RESULT).read_text(encoding="utf-8"))
    assert data["quick"]
    recalculate(data)


def distribution(rows: list[Row], origin: str, end: str = "published_ns") -> Row:
    values = sorted((r[end] - r[origin]) / 1_000_000 for r in rows)
    assert values[0] > 0
    n = len(values)
    return dict(
        mean=math.fsum(values) / n, p50=values[(n - 1) // 2], p95=values[(95 * n - 1) // 100]
    )


def triple(stats: Row) -> str:
    return f"{stats['mean']:.2f} / {stats['p50']:.2f} / {stats['p95']:.2f}"


def recalculate(data: Row) -> list[list[str]]:
    names = (
        "benchmarks/run_fault_benchmark.py",
        "packages/reqgraph-core/src/reqgraph/runtime.py",
        "packages/reqgraph-core/src/reqgraph/operations.py",
        "apps/server/api/worker.py",
    )
    hashes = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}
    assert data["source_files_sha256"] == hashes
    assert (
        data["source_manifest_sha256"]
        == hashlib.sha256(
            json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    )
    assert datetime.fromisoformat(data["started_at_utc"]) <= datetime.fromisoformat(
        data["completed_at_utc"]
    )
    quick = data["quick"]
    summary = data["summary"]
    cells: list[list[str]] = []
    refs = data["references"]
    assert len(refs) == (4 if quick else 48)

    def verify(rows: list[Row], n: int, epoch: int) -> None:
        assert len(rows) == len({t["job"] for t in rows}) == n
        for t in rows:
            assert t["results"] == 1 and t["epoch"] == epoch
            assert t["sha256"] == refs[t["case"]]
            assert t["artifact_sha256"] == t["ledger_sha256"]
            assert len(bytes.fromhex(t["artifact_sha256"])) == 32
            assert t["claimed_ns"] < t["published_ns"]

    n = 8 if quick else 240
    matrix = [(1, "processes"), (4, "processes"), (8, "processes"), (4, "threads")]
    for run, s, (workers, mode) in zip(
        data["throughput"], summary["throughput"], matrix, strict=True
    ):
        assert (run["workers"], run["mode"]) == (workers, mode)
        rows = run["trials"]
        verify(rows, n, 1)
        assert Counter(t["case"] for t in rows) == {k: n // len(refs) for k in refs}
        assert min(t["claimed_ns"] for t in rows) >= run["start_ns"]
        elapsed_ns = max(t["published_ns"] - run["start_ns"] for t in rows)
        rate = n * 1_000_000_000 / elapsed_ns
        assert run["latency_ms"] == [(t["published_ns"] - t["claimed_ns"]) / 1e6 for t in rows]
        latency = distribution(rows, "claimed_ns")
        locks = sum(run["lock_errors"].values())
        assert len(run["lock_errors"]) == (workers if mode == "processes" else 1)
        assert s == dict(
            mode=mode,
            workers=workers,
            jobs=n,
            verified=n,
            duplicate_commits=0,
            lock_errors=locks,
            jobs_s=rate,
            latency_ms=latency,
        )
        label = f"{workers} {mode}" if workers > 1 else "1 process"
        cells.append(
            [
                label,
                str(n),
                f"{rate:.2f}",
                f"{latency['p50']:.2f}",
                f"{latency['p95']:.2f}",
                str(locks),
                "0",
                f"{n}/{n}",
            ]
        )

    keys, probes = (4, 2) if quick else (100, 25)
    rows = data["storm"]["trials"]
    assert data["storm"]["submission_ms"] == [(t["end_ns"] - t["start_ns"]) / 1e6 for t in rows]
    assert data["storm"]["clients"] == 8
    assert Counter(t["outcome"] for t in rows) == dict(
        created=keys, replay=3 * keys, conflict=probes
    )
    assert len({t["job"] for t in rows if "job" in t}) == keys
    for i in range(keys):
        ids = [t["job"] for t in rows if t["key"] == i and "job" in t]
        assert len(ids) == 4 and len(set(ids)) == 1
    elapsed = max(t["end_ns"] for t in rows) - min(t["start_ns"] for t in rows)
    rate = len(rows) * 1_000_000_000 / elapsed
    assert summary["storm"] == dict(
        clients=8, requests=len(rows), req_s=rate, created=keys, prevented=3 * keys, rejected=probes
    )
    cells.append(
        ["8", str(len(rows)), f"{rate:.2f}", str(keys), str(3 * keys), f"{probes}/{probes}"]
    )

    n = 6 if quick else 120
    rows = data["faults"]["trials"]
    verify(rows, n, 2)
    assert data["faults"]["recovery_ms"] == [
        (t["published_ns"] - t["fault_ns"]) / 1e6 for t in rows
    ]
    assert data["faults"]["workers"] == 4
    assert Counter(t["fault"] for t in rows) == dict(
        crash_after_claim=n // 3, crash_mid_execution=n // 3, stall_beyond_lease_ttl=n // 3
    )
    for t in rows:
        assert t["fault_ns"] <= t["claimed_ns"]
        if t["fault"] == "stall_beyond_lease_ttl":
            assert t["stale"] >= 1 and t["fenced"] >= 2
    stale = sum(t["stale"] for t in rows)
    fenced = sum(t["fenced"] for t in rows)
    latency = distribution(rows, "fault_ns")
    assert summary["faults"] == dict(
        jobs=n,
        recovered=n,
        verified=n,
        workers=4,
        duplicate_commits=0,
        stale_commits_rejected=stale,
        fenced_out=fenced,
        recovery_ms=latency,
    )
    cells.append(
        [
            "4 threads (in-process)",
            f"{n}/{n}",
            "0",
            str(stale),
            str(fenced),
            f"{n}/{n}",
            triple(latency),
        ]
    )

    n = 1 if quick else 24
    for run, s, (ttl, poll) in zip(
        data["kills"], summary["kills"], [(250, 20), (1000, 50)], strict=True
    ):
        assert (run["ttl_ms"], run["poll_ms"]) == (ttl, poll)
        rows = run["trials"]
        verify(rows, n, 2)
        for t in rows:
            assert t["exit_code"] != 0 and t["victim_pid"] > 0
            assert t["victim_claim_ns"] < t["watching_ns"] < t["heartbeat_ns"] <= t["kill_ns"]
            assert t["kill_ns"] <= t["death_ns"] < t["expiry_ns"] <= t["claimed_ns"]
            assert t["expiry_ns"] - t["heartbeat_ns"] == ttl * 1_000_000
        assert run["crash_to_reclaim_ms"] == [(t["claimed_ns"] - t["death_ns"]) / 1e6 for t in rows]
        assert run["crash_to_completion_mttr_ms"] == [
            (t["published_ns"] - t["death_ns"]) / 1e6 for t in rows
        ]
        reclaim = distribution(rows, "death_ns", "claimed_ns")
        complete = distribution(rows, "death_ns")
        complete["max"] = max((t["published_ns"] - t["death_ns"]) / 1e6 for t in rows)
        assert s == dict(
            ttl_ms=ttl,
            poll_ms=poll,
            killed=n,
            jobs=n,
            recovered=n,
            verified=n,
            duplicate_commits=0,
            crash_to_reclaim_ms=reclaim,
            crash_to_completion_mttr_ms=complete,
        )
        cells.append(
            [
                str(ttl),
                str(poll),
                str(n),
                f"{n}/{n}",
                "0",
                f"{n}/{n}",
                triple(reclaim),
                triple(complete),
                f"{complete['max']:.2f}",
            ]
        )
    return cells


def test_published_results_and_markdown() -> None:
    data = json.loads((ROOT / "benchmarks" / RESULT).read_text(encoding="utf-8"))
    assert not data["quick"]
    expected = recalculate(data)
    module = runpy.run_path(str(SCRIPT))
    corpus = module["Corpus"](False)
    assert (
        data["corpus_sha256"] == hashlib.sha256(canonical_json(corpus.cases).encode()).hexdigest()
    )
    assert data["references"] == corpus.refs
    report = (ROOT / "BENCHMARKS.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert readme.count(module["BEGIN"]) == readme.count(module["END"]) == 1
    assert data["source_manifest_sha256"] in report
    assert report == module["render"](data)
    assert readme.count(report) == 1
    numeric = [
        [c.strip() for c in line.strip("|").split("|")]
        for line in report.splitlines()
        if line.startswith("| ") and line[2].isdigit()
    ]
    assert numeric == expected


def test_refuse_changed_source(tmp_path: Path) -> None:
    module = runpy.run_path(str(SCRIPT))
    data = json.loads((ROOT / "benchmarks" / RESULT).read_text(encoding="utf-8"))
    data["source_files_sha256"] = {
        **module["source_hashes"](),
        "apps/server/api/worker.py": "changed",
    }
    with pytest.raises(RuntimeError, match="sources changed"):
        module["publish"](data, tmp_path)
    assert not (tmp_path / RESULT).exists()
