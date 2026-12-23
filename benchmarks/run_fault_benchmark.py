"""Offline, single-host durable execution experiments. See BENCHMARKS.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from queue import Queue
from typing import Any

from pydantic import BaseModel
from reqgraph.canonical import canonical_json, to_canonical_data
from reqgraph.operations import native_handlers
from reqgraph.runtime import (
    ExecutionRequest,
    ExecutionWorker,
    Fault,
    IdempotencyConflictError,
    InjectedCrash,
    Lease,
    SQLiteExecutionStore,
    StaleLeaseError,
)
from reqgraph.telemetry import CancellationToken, TraceRecorder
from reqgraph_scenarios.corpus import builtin_corpus
from reqgraph_scenarios.materialize import materialize_scenario

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    str(ROOT / p)
    for p in ("packages/reqgraph-core/src", "packages/reqgraph-scenarios/src", "apps/server")
]
Row = dict[str, Any]
now = time.monotonic_ns
KINDS = ("compile", "evaluate", "allocation", "audit")
FAULTS: tuple[Fault, ...] = ("crash_after_claim", "crash_mid_execution", "stall_beyond_lease_ttl")
BEGIN = "<!-- reqgraph-fault-benchmark:start -->"
END = "<!-- reqgraph-fault-benchmark:end -->"


SOURCE_FILES = (
    "benchmarks/run_fault_benchmark.py",
    "packages/reqgraph-core/src/reqgraph/runtime.py",
    "packages/reqgraph-core/src/reqgraph/operations.py",
    "apps/server/api/worker.py",
)


def source_hashes() -> dict[str, str]:
    try:
        return {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCE_FILES
        }
    except OSError as exc:
        raise RuntimeError("Cannot verify benchmark sources") from exc


def check(ok: object, message: str) -> None:
    if not ok:
        raise RuntimeError(message)


def sha(data: str) -> str:
    return hashlib.sha256(data.encode()).hexdigest()


def result_hash(model: BaseModel) -> str:
    # Canonicalize typed sets without reordering sequences such as assignments.
    data = to_canonical_data(model)
    data.pop("trace_bundle", None)
    run = data.get("run") or data.get("allocation_run")
    if run:
        run["solution_set"]["stats"].pop("wall_time_ms", None)
        run.pop("semantic_fingerprint", None)
        data.pop("semantic_fingerprint", None)
    return sha(canonical_json(data))


class Corpus:
    def __init__(self, quick: bool) -> None:
        self.cases: dict[str, ExecutionRequest] = {}
        self.models: dict[str, type[BaseModel]] = {}
        self.refs: dict[str, str] = {}
        handlers = native_handlers()
        scenarios = builtin_corpus()
        for scenario in scenarios[2:3] if quick else scenarios:
            data = to_canonical_data(materialize_scenario(scenario).world)
            data["context"]["as_of"] = "2026-07-01"
            for kind in KINDS:
                key = f"{scenario.scenario_id}/{kind}"
                payload = {"program": data["program"]} if kind == "compile" else data
                self.cases[key] = ExecutionRequest(kind=kind, payload=payload)
                result = handlers[kind](
                    payload, CancellationToken(), TraceRecorder("reference"), lambda *_: None
                )
                self.refs[key] = result_hash(result)
                self.models[key] = type(result)
        self.keys = list(self.cases)

    def case(self, index: int) -> str:
        return self.keys[index % len(self.keys)]

    def request(self, key: str, identity: str) -> ExecutionRequest:
        return self.cases[key].model_copy(update={"idempotency_key": identity})

    def submit(self, store: SQLiteExecutionStore, key: str, index: int) -> str:
        job, created = store.create_job(self.request(key, str(index)))
        check(created, "unexpected replay")
        return job.job_id

    def verify(self, db: sqlite3.Connection, job: str, key: str, observed: int) -> Row:
        row = db.execute(
            """SELECT j.*, c.fencing_token AS epoch,a.payload_json,
                         (SELECT count(*) FROM execution_artifacts WHERE job_id=j.job_id AND kind='result') AS results
                         FROM execution_jobs j JOIN execution_commits c USING(job_id)
                         JOIN execution_artifacts a ON a.artifact_id=c.artifact_id AND a.job_id=j.job_id
                         WHERE j.job_id=? AND a.artifact_id=j.result_artifact_id AND a.kind='result'""",
            (job,),
        ).fetchone()
        check(
            row and row["status"] == "succeeded" and row["epoch"] == row["fencing_token"],
            f"missing commit {job}",
        )
        raw = row["payload_json"]
        actual = result_hash(self.models[key].model_validate_json(raw))
        check(
            sha(raw) == row["result_sha256"] and actual == self.refs[key],
            f"digest mismatch {key} {actual} vs {self.refs[key]}",
        )
        check(
            row["results"] == 1 and row["claimed_at_ns"] <= row["completed_at_ns"] <= observed,
            "invalid publication",
        )
        return dict(
            job=job,
            case=key,
            sha256=actual,
            artifact_sha256=sha(raw),
            ledger_sha256=row["result_sha256"],
            results=row["results"],
            epoch=row["epoch"],
            claimed_ns=row["claimed_at_ns"],
            published_ns=observed,
            stale=row["stale_commits_rejected"],
            fenced=row["fenced_out"],
        )


@contextmanager
def database(
    folder: Path, name: str, ttl: int = 30000
) -> Iterator[tuple[SQLiteExecutionStore, sqlite3.Connection]]:
    store = SQLiteExecutionStore(folder / f"{name}.sqlite3", lease_ttl_ns=ttl * 1_000_000)
    with closing(sqlite3.connect(store.path, isolation_level=None, timeout=30)) as db:
        db.row_factory = sqlite3.Row
        yield store, db


class Child:
    def __init__(
        self, store: SQLiteExecutionStore, name: str, poll: int, *, victim: bool = False
    ) -> None:
        self.name = name
        cmd = [
            sys.executable,
            "-m",
            "api.worker",
            "--db",
            str(store.path),
            "--worker-id",
            name,
            "--poll-ms",
            str(poll),
            "--lease-ttl-ms",
            str(store.lease_ttl_ns // 1_000_000),
        ]
        cmd += ["--once", "--hold-before-commit"] if victim else ["--controlled"]
        flags = 0
        startup = None
        if sys.platform == "win32":
            flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = subprocess.SW_HIDE
        self.proc = subprocess.Popen(
            cmd,
            env={**os.environ, "PYTHONPATH": os.pathsep.join(SOURCES)},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            creationflags=flags,
            startupinfo=startup,
        )
        self.lines: Queue[str] = Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self) -> None:
        assert self.proc.stdout
        for line in self.proc.stdout:
            self.lines.put(line.strip())
        self.lines.put("")

    def receive(self) -> str:
        line = self.lines.get(timeout=120)
        check(line, f"{self.name} exited prematurely")
        return line

    def send(self, command: str) -> None:
        assert self.proc.stdin
        self.proc.stdin.write(command + "\n")
        self.proc.stdin.flush()

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait(timeout=15)
        self.reader.join(timeout=5)
        if self.proc.stdin:
            self.proc.stdin.close()
        if self.proc.stdout:
            self.proc.stdout.close()


@contextmanager
def children(store: SQLiteExecutionStore, n: int, poll: int) -> Iterator[list[Child]]:
    with ExitStack() as stack:
        workers = [stack.enter_context(closing(Child(store, f"peer-{i}", poll))) for i in range(n)]
        for worker in workers:
            check(worker.receive() == "ready", "worker startup")
        yield workers
        for worker in workers:
            assert worker.proc.stdin
            worker.proc.stdin.close()
        for worker in workers:
            check(worker.proc.wait(timeout=15) == 0, "worker error")


def throughput(folder: Path, corpus: Corpus, n: int, count: int, threads: bool) -> Row:
    mode = "threads" if threads else "processes"
    with database(folder, f"{mode}-{n}") as (store, db):
        jobs = {corpus.submit(store, corpus.case(i), i): corpus.case(i) for i in range(count)}
        times: dict[str, tuple[int, str]] = {}
        locks: dict[str, int] = {}
        if threads:
            initial = store.lock_errors
            gate = threading.Barrier(n + 1, timeout=30)

            def drain(i: int) -> dict[str, tuple[int, str]]:
                worker = ExecutionWorker(store, native_handlers(), f"thread-{i}")
                records = {}
                gate.wait()
                while (lease := worker.run_once()) is not None:
                    records[lease.job_id] = (now(), worker.worker_id)
                return records

            with ThreadPoolExecutor(n) as pool:
                futures = [pool.submit(drain, i) for i in range(n)]
                start = now()
                gate.wait()
                for future in futures:
                    times.update(future.result())
            locks["thread_pool"] = store.lock_errors - initial
        else:
            with children(store, n, 20) as group:
                start = now()
                for child in group:
                    child.send("drain")
                for child in group:
                    while not (line := child.receive()).startswith("done "):
                        job, ts = json.loads(line)
                        times[job] = (ts, child.name)
                    locks[child.name] = int(line.split()[1])
        check(jobs.keys() == times.keys(), "incomplete batch")
        rows = [
            dict(corpus.verify(db, j, k, times[j][0]), worker=times[j][1]) for j, k in jobs.items()
        ]
        check(all(r["epoch"] == 1 for r in rows), "unexpected retry")
        # A surfaced sqlite3.Error aborts this run. No failed worker is discarded.
        return dict(mode=mode, workers=n, start_ns=start, trials=rows, lock_errors=locks)


def storm(folder: Path, corpus: Corpus, n: int, conflicts: int) -> Row:
    with database(folder, "storm") as (store, db):

        def submit(i: int, mutate: bool = False) -> Row:
            request = corpus.request(corpus.case(i), str(i))
            if mutate:
                request = request.model_copy(update={"payload": {**request.payload, "revision": 2}})
            t = now()
            try:
                job, created = store.create_job(request)
                check(not mutate, "accepted conflicting submission")
                return dict(
                    key=i,
                    start_ns=t,
                    end_ns=now(),
                    job=job.job_id,
                    outcome="created" if created else "replay",
                )
            except IdempotencyConflictError:
                if not mutate:
                    raise
                return dict(key=i, start_ns=t, end_ns=now(), outcome="conflict")

        with ThreadPoolExecutor(8) as pool:
            rows = list(pool.map(submit, [i for i in range(n) for _ in range(4)]))
            rows.extend(pool.map(submit, range(conflicts), [True] * conflicts))
        check(
            db.execute("SELECT count(*) FROM execution_jobs").fetchone()[0] == n, "storm row count"
        )
        return dict(clients=8, trials=rows)


def faults(folder: Path, corpus: Corpus, count: int) -> Row:
    ttl = 500
    with database(folder, "faults", ttl) as (store, db):
        jobs = [corpus.submit(store, corpus.case(i), i) for i in range(count)]

        # Two pairs run concurrently. Each pair has one failed owner and one rescuer.
        def pair(offset: int) -> list[Row]:
            owner = ExecutionWorker(store, native_handlers(), f"owner-{offset}")
            peer = ExecutionWorker(store, native_handlers(), f"peer-{offset}")
            records = []
            with ThreadPoolExecutor(1) as rescue:
                for i in range(offset, count, 2):
                    job = jobs[i]
                    fault = FAULTS[i % 3]

                    def recover(job: str = job) -> int:
                        deadline = now() + 15_000_000_000
                        while peer.run_once(job_id=job) is None:
                            check(now() < deadline, "recovery timeout")
                            time.sleep(0.01)
                        return now()

                    def stall(lease: Lease, times: dict[str, int], recover: Any = recover) -> None:
                        times["fault_ns"] = now()
                        times["published"] = rescue.submit(recover).result()
                        try:
                            store.heartbeat(lease.job_id, lease.worker_id, lease.fencing_token)
                        except StaleLeaseError:
                            return
                        raise AssertionError("zombie renewed")

                    timing: dict[str, int] = {}
                    try:
                        owner.run_once(job_id=job, fault=fault, stall=partial(stall, times=timing))
                    except InjectedCrash:
                        check(fault != "stall_beyond_lease_ttl", "incorrect fault")
                        timing["fault_ns"] = now()
                        timing["published"] = rescue.submit(recover).result()
                    except StaleLeaseError:
                        check(
                            fault == "stall_beyond_lease_ttl" and "published" in timing,
                            "premature fencing",
                        )
                    else:
                        raise AssertionError("missing fault")
                    records.append(dict(index=i, fault=fault, worker=peer.worker_id, **timing))
            return records

        with ThreadPoolExecutor(2) as owners:
            events = [event for batch in owners.map(pair, range(2)) for event in batch]
        trials = []
        for event in events:
            i = event.pop("index")
            row = corpus.verify(db, jobs[i], corpus.case(i), event.pop("published"))
            check(row["epoch"] == 2 and row["claimed_ns"] >= event["fault_ns"], "fault missed")
            if event["fault"] == "stall_beyond_lease_ttl":
                check(row["stale"] >= 1 and row["fenced"] >= 2, "missing zombie rejection")
            trials.append({**row, **event})
        return dict(workers=4, ttl_ms=ttl, trials=trials)


def kills(folder: Path, corpus: Corpus, ttl: int, poll: int, count: int) -> Row:
    trials = []
    with database(folder, f"kill-{ttl}", ttl) as (store, db), children(store, 1, poll) as group:
        peer = group[0]
        eligible = [
            k
            for k in corpus.keys
            if k.endswith(("/evaluate", "/audit"))
            and corpus.cases[k]
            .payload["program"]
            .get("effective_interval", {})
            .get("valid_from", "")
            <= "2026-07-01"
        ]
        for i in range(count):
            key = eligible[i % len(eligible)]
            job = corpus.submit(store, key, i)
            with closing(Child(store, f"victim-{i}", poll, victim=True)) as child:
                deadline = now() + 45_000_000_000

                def live(
                    job: str = job, child: Child = child, deadline: int = deadline
                ) -> sqlite3.Row:
                    check(child.proc.poll() is None and now() < deadline, "victim unavailable")
                    row: sqlite3.Row = db.execute(
                        "SELECT * FROM execution_jobs WHERE job_id=?", (job,)
                    ).fetchone()
                    return row

                while (held := live())["progress"] < 0.98:
                    time.sleep(0.005)
                peer.send(job)
                check(peer.receive() == "watching", "peer not ready")
                watching = now()
                # Require a persisted renewal *after* the barrier and peer readiness.
                while (before := live())["renewed_at_ns"] <= watching:
                    time.sleep(0.002)
                check(
                    before["status"] == "running"
                    and before["worker_id"] == child.name
                    and before["fencing_token"] == 1
                    and now() < before["lease_expires_at_ns"],
                    "not live",
                )
                sent = now()
                child.proc.kill()
                code = child.proc.wait(timeout=10)
                death = now()
                check(code != 0, "normal exit")
                dead = db.execute("SELECT * FROM execution_jobs WHERE job_id=?", (job,)).fetchone()
                check(
                    dead["status"] == "running"
                    and dead["worker_id"] == child.name
                    and dead["result_artifact_id"] is None,
                    "unexpected victim commit",
                )
                replay, created = store.create_job(corpus.request(key, str(i)))
                check(not created and replay.job_id == job, "replay mismatch")
                recovered, ts, cold_import = json.loads(peer.receive())
                row = corpus.verify(db, job, key, ts)
                check(
                    recovered == job
                    and row["epoch"] == 2
                    and death < dead["lease_expires_at_ns"] <= row["claimed_ns"],
                    "invalid recovery timeline",
                )
                trials.append(
                    dict(
                        **row,
                        worker=peer.name,
                        victim_pid=child.proc.pid,
                        cold_ortools_import=cold_import,
                        exit_code=code,
                        victim_claim_ns=held["claimed_at_ns"],
                        watching_ns=watching,
                        heartbeat_ns=dead["renewed_at_ns"],
                        expiry_ns=dead["lease_expires_at_ns"],
                        kill_ns=sent,
                        death_ns=death,
                    )
                )
            print(f"TTL {ttl}: {i + 1}/{count}", flush=True)
    return dict(ttl_ms=ttl, poll_ms=poll, trials=trials)


def measure(folder: Path, quick: bool) -> Row:
    corpus = Corpus(quick)
    data: Row = dict(
        quick=quick,
        platform=sys.platform,
        python=platform.python_version(),
        sqlite=sqlite3.sqlite_version,
        corpus_sha256=sha(canonical_json(corpus.cases)),
        references=corpus.refs,
    )
    data["throughput"] = []
    for n, threaded in [(1, False), (4, False), (8, False), (4, True)]:
        print(f"Batch {n} threads={threaded}", flush=True)
        data["throughput"].append(throughput(folder, corpus, n, 8 if quick else 240, threaded))
    print("Storm", flush=True)
    data["storm"] = storm(folder, corpus, 4 if quick else 100, 2 if quick else 25)
    print("Faults", flush=True)
    data["faults"] = faults(folder, corpus, 6 if quick else 120)
    data["kills"] = [
        kills(folder, corpus, ttl, poll, 1 if quick else 24)
        for ttl, poll in [(250, 20), (1000, 50)]
    ]
    return data


def stats(values: list[float]) -> Row:
    ordered = sorted(values)
    return {
        "mean": statistics.fmean(values),
        "p50": ordered[math.ceil(0.50 * len(values)) - 1],
        "p95": ordered[math.ceil(0.95 * len(values)) - 1],
    }


def summarize(data: Row) -> Row:
    def verification(rows: list[Row]) -> Row:
        return dict(
            jobs=len(rows),
            duplicate_commits=sum(max(0, r["results"] - 1) for r in rows),
            verified=sum(
                r["sha256"] == data["references"][r["case"]]
                and r["artifact_sha256"] == r["ledger_sha256"]
                for r in rows
            ),
        )

    batches = []
    for run in data["throughput"]:
        rows = run["trials"]
        elapsed = max(r["published_ns"] for r in rows) - run["start_ns"]
        batches.append(
            dict(
                **verification(rows),
                mode=run["mode"],
                workers=run["workers"],
                jobs_s=len(rows) * 1e9 / elapsed,
                lock_errors=sum(run["lock_errors"].values()),
                latency_ms=stats([(r["published_ns"] - r["claimed_ns"]) / 1e6 for r in rows]),
            )
        )
    rows = data["storm"]["trials"]
    duration = max(r["end_ns"] for r in rows) - min(r["start_ns"] for r in rows)
    storm_stats = dict(
        clients=data["storm"]["clients"],
        requests=len(rows),
        req_s=len(rows) * 1e9 / duration,
        created=sum(r["outcome"] == "created" for r in rows),
        prevented=sum(r["outcome"] == "replay" for r in rows),
        rejected=sum(r["outcome"] == "conflict" for r in rows),
    )

    def recoveries(rows: list[Row], source: str) -> Row:
        return dict(
            **verification(rows),
            recovered=sum(r["epoch"] == 2 and r["results"] == 1 for r in rows),
            recovery_ms=stats([(r["published_ns"] - r[source]) / 1e6 for r in rows]),
        )

    rows = data["faults"]["trials"]
    fault_stats = dict(
        **recoveries(rows, "fault_ns"),
        workers=data["faults"]["workers"],
        stale_commits_rejected=sum(r["stale"] for r in rows),
        fenced_out=sum(r["fenced"] for r in rows),
    )
    profiles = []
    for profile in data["kills"]:
        rows = profile["trials"]
        recovered = recoveries(rows, "death_ns")
        recovered["crash_to_completion_mttr_ms"] = recovered.pop("recovery_ms")
        recovered["crash_to_completion_mttr_ms"]["max"] = max(
            (r["published_ns"] - r["death_ns"]) / 1e6 for r in rows
        )
        profiles.append(
            dict(
                **recovered,
                ttl_ms=profile["ttl_ms"],
                poll_ms=profile["poll_ms"],
                killed=sum(r["exit_code"] != 0 for r in rows),
                crash_to_reclaim_ms=stats([(r["claimed_ns"] - r["death_ns"]) / 1e6 for r in rows]),
            )
        )
    return dict(throughput=batches, storm=storm_stats, faults=fault_stats, kills=profiles)


def render(data: Row) -> str:
    s = summarize(data)

    def triple(d: Row) -> str:
        return " / ".join(f"{d[k]:.2f}" for k in ("mean", "p50", "p95"))

    one, four, eight, threads = s["throughput"]
    scale = eight["jobs_s"] / one["jobs_s"]
    tail = "higher" if eight["latency_ms"]["p95"] > four["latency_ms"]["p95"] else "lower"
    plateau = (
        "Throughput largely plateaued beyond four workers. "
        if eight["jobs_s"] <= 1.25 * max(four["jobs_s"], threads["jobs_s"])
        else ""
    )
    cold_max = all(
        max(run["trials"], key=lambda r: r["published_ns"] - r["death_ns"])["cold_ortools_import"]
        for run in data["kills"]
    )
    cold_note = (
        "Both maxima occurred on the peer’s first recovery requiring a cold OR-Tools import. "
        if cold_max
        else "A peer’s first audit requiring OR-Tools can include cold import overhead. "
    )
    lines = [
        BEGIN,
        "## SQLite WAL worker benchmark",
        "",
        "A single host coordinates workers with `BEGIN IMMEDIATE`, automatic heartbeats and a monotonically increasing `fencing_token` per job. Workers may execute a handler more than once. Each successful job publishes its result atomically with a single `execution_commits` row. Multi-node consensus is outside this benchmark.",
        "",
        f"Reproduce offline on {data['platform']} with Python {data['python']} and SQLite {data['sqlite']} using `.\\.venv\\Scripts\\python.exe benchmarks\\run_fault_benchmark.py`. [Raw trials](benchmarks/fault_injection_results.json) use monotonic nanoseconds.",
        "",
        f"Source manifest SHA-256 `{data['source_manifest_sha256']}`.",
        "",
        f"Corpus SHA-256 `{data['corpus_sha256']}`. The mix covers compile, evaluate, allocation and audit across the built-in scenarios as of 2026-07-01.",
        "",
        "Each SHA match verifies the stored bytes against the digest saved at commit and the canonical result against its precomputed reference. The reference omits trace bundles, solver wall time and the two fingerprints that incorporate that time. Percentiles use nearest rank.",
        "",
        "### 1. Mixed workload",
        "",
        "Throughput spans warm worker release to the last observed commit of a preloaded queue. Job latency spans claim to observed commit, excluding queue wait.",
        "",
        f"Eight processes delivered {scale:.2f}× the throughput of one, {eight['jobs_s'] / four['jobs_s']:.2f}× that of four processes and {eight['jobs_s'] / threads['jobs_s']:.2f}× that of four threads. {plateau}The {tail} p95 at eight processes versus four is consistent with workers queuing for the single SQLite WAL writer under `BEGIN IMMEDIATE`.",
        "",
        "| Workers | Jobs | Jobs/s | p50 ms | p95 ms | Lock errors | Duplicate commits | SHA matches |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for b in s["throughput"]:
        lines.append(
            f"| {b['workers']} {b['mode'] if b['workers'] > 1 else 'process'} | {b['jobs']} | {b['jobs_s']:.2f} | {b['latency_ms']['p50']:.2f} | {b['latency_ms']['p95']:.2f} | {b['lock_errors']} | {b['duplicate_commits']} | {b['verified']}/{b['jobs']} |"
        )
    a = s["storm"]
    f = s["faults"]
    lines.extend(
        [
            "",
            "### 2. Idempotency and conflicts",
            "",
            "Requests/s covers concurrent `create_job` submissions, deduplication and changed-payload rejection at the store. Separate API tests verify HTTP 409. Worker execution and HTTP latency are excluded.",
            "",
            "| Clients | Requests | Requests/s | Created | Duplicates prevented | Conflicts rejected |",
            "|---:|---:|---:|---:|---:|---:|",
            f"| {a['clients']} | {a['requests']} | {a['req_s']:.2f} | {a['created']} | {a['prevented']} | {a['rejected']}/{a['requests'] - a['created'] - a['prevented']} |",
            "",
            "### 3. Injected failures and zombie fencing",
            "",
            f"Two thread pairs rotate through crashes after claim, crashes during execution and stalls with renewal stopped. The lease lasts {data['faults']['ttl_ms']} ms. Recovery spans fault detection to peer publication. Fenced writes include stale commits and late heartbeats.",
            "",
            "| Workers | Recovered | Duplicate commits | Stale commits rejected | Fenced writes | SHA matches | Recovery mean / p50 / p95 ms |",
            "|---:|---:|---:|---:|---:|---:|---:|",
            f"| {f['workers']} threads (in-process) | {f['recovered']}/{f['jobs']} | {f['duplicate_commits']} | {f['stale_commits_rejected']} | {f['fenced_out']} | {f['verified']}/{f['jobs']} | {triple(f['recovery_ms'])} |",
            "",
            "### 4. Live subprocess termination",
            "",
            "At a post-compute, pre-commit hold on `evaluate` and `audit` jobs, the parent observes a fresh heartbeat with a peer watching, then calls `proc.kill()` on the live worker. Timing starts at confirmed process death. MTTR includes the remaining lease, polling delay, deterministic re-execution and atomic publication.",
            "",
            cold_note
            + "With 24 trials, nearest-rank p95 excludes the maximum, so a slow recovery can raise the mean above p95.",
            "",
            "| Lease ms | Poll ms | Killed | Recovered | Duplicate commits | SHA matches | Reclaim mean / p50 / p95 ms | MTTR mean / p50 / p95 ms | MTTR max ms |",
            "|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for p in s["kills"]:
        lines.append(
            f"| {p['ttl_ms']} | {p['poll_ms']} | {p['killed']} | {p['recovered']}/{p['jobs']} | {p['duplicate_commits']} | {p['verified']}/{p['jobs']} | {triple(p['crash_to_reclaim_ms'])} | {triple(p['crash_to_completion_mttr_ms'])} | {p['crash_to_completion_mttr_ms']['max']:.2f} |"
        )
    return "\n".join([*lines, END, ""])


def publish(data: Row, folder: Path) -> None:
    # Keep the original clock readings as well as convenient, unrounded sample arrays.
    for run in data["throughput"]:
        run["latency_ms"] = [(r["published_ns"] - r["claimed_ns"]) / 1e6 for r in run["trials"]]
    data["storm"]["submission_ms"] = [
        (r["end_ns"] - r["start_ns"]) / 1e6 for r in data["storm"]["trials"]
    ]
    data["faults"]["recovery_ms"] = [
        (r["published_ns"] - r["fault_ns"]) / 1e6 for r in data["faults"]["trials"]
    ]
    for run in data["kills"]:
        run["crash_to_reclaim_ms"] = [
            (r["claimed_ns"] - r["death_ns"]) / 1e6 for r in run["trials"]
        ]
        run["crash_to_completion_mttr_ms"] = [
            (r["published_ns"] - r["death_ns"]) / 1e6 for r in run["trials"]
        ]
    data["summary"] = summarize(data)
    path = folder / "fault_injection_results.json"
    if source_hashes() != data["source_files_sha256"]:
        raise RuntimeError("Benchmark sources changed during execution")
    data["completed_at_utc"] = datetime.now(UTC).isoformat()
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    block = render(json.loads(path.read_text(encoding="utf-8")))
    if data["quick"]:
        return
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    if BEGIN in text:
        check(text.count(BEGIN) == text.count(END) == 1, "ambiguous benchmark markers")
        text = text[: text.index(BEGIN)] + block.rstrip() + text[text.index(END) + len(END) :]
    else:
        check("## Compatibility" in text and END not in text, "README insertion point missing")
        text = text.replace("## Compatibility", block + "\n## Compatibility", 1)
    (ROOT / "BENCHMARKS.md").write_text(block, encoding="utf-8")
    readme.write_text(text, encoding="utf-8")


def main() -> None:
    started = datetime.now(UTC).isoformat()
    hashes = source_hashes()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--output-dir", type=Path, help="Optional scratch directory for quick JSON")
    args = parser.parse_args()
    if args.output_dir and (not args.quick or args.output_dir.resolve() == ROOT / "benchmarks"):
        parser.error("Choose a separate quick output directory")
    with tempfile.TemporaryDirectory(prefix="reqgraph-") as tmp:
        out = (args.output_dir or Path(tmp)) if args.quick else ROOT / "benchmarks"
        out.mkdir(parents=True, exist_ok=True)
        data = measure(Path(tmp), args.quick)
        data.update(
            started_at_utc=started,
            source_files_sha256=hashes,
            source_manifest_sha256=sha(canonical_json(hashes)),
        )
        publish(data, out)
        print(json.dumps(data["summary"]))


if __name__ == "__main__":
    main()
