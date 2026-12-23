<!-- reqgraph-fault-benchmark:start -->
## SQLite WAL worker benchmark

A single host coordinates workers with `BEGIN IMMEDIATE`, automatic heartbeats and a monotonically increasing `fencing_token` per job. Workers may execute a handler more than once. Each successful job publishes its result atomically with a single `execution_commits` row. Multi-node consensus is outside this benchmark.

Reproduce offline on win32 with Python 3.13.5 and SQLite 3.50.2 using `.\.venv\Scripts\python.exe benchmarks\run_fault_benchmark.py`. [Raw trials](benchmarks/fault_injection_results.json) use monotonic nanoseconds.

Source manifest SHA-256 `23f66b7b8f68a0e1a2510e577514b1d4f07dd469c93d71df251c15349ff524f3`.

Corpus SHA-256 `b01eaf4a3ead0c60594e7e151b5628ba019bb668e20edeae53c20b0766d19b93`. The mix covers compile, evaluate, allocation and audit across the built-in scenarios as of 2026-07-01.

Each SHA match verifies the stored bytes against the digest saved at commit and the canonical result against its precomputed reference. The reference omits trace bundles, solver wall time and the two fingerprints that incorporate that time. Percentiles use nearest rank.

### 1. Mixed workload

Throughput spans warm worker release to the last observed commit of a preloaded queue. Job latency spans claim to observed commit, excluding queue wait.

Eight processes delivered 1.26× the throughput of one, 0.64× that of four processes and 0.58× that of four threads. Throughput largely plateaued beyond four workers. The higher p95 at eight processes versus four is consistent with workers queuing for the single SQLite WAL writer under `BEGIN IMMEDIATE`.

| Workers | Jobs | Jobs/s | p50 ms | p95 ms | Lock errors | Duplicate commits | SHA matches |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 process | 240 | 7.39 | 122.09 | 150.48 | 0 | 0 | 240/240 |
| 4 processes | 240 | 14.48 | 157.50 | 626.32 | 0 | 0 | 240/240 |
| 8 processes | 240 | 9.27 | 220.81 | 2218.54 | 0 | 0 | 240/240 |
| 4 threads | 240 | 15.86 | 151.46 | 538.82 | 0 | 0 | 240/240 |

### 2. Idempotency and conflicts

Requests/s covers concurrent `create_job` submissions, deduplication and changed-payload rejection at the store. Separate API tests verify HTTP 409. Worker execution and HTTP latency are excluded.

| Clients | Requests | Requests/s | Created | Duplicates prevented | Conflicts rejected |
|---:|---:|---:|---:|---:|---:|
| 8 | 425 | 164.40 | 100 | 300 | 25/25 |

### 3. Injected failures and zombie fencing

Two thread pairs rotate through crashes after claim, crashes during execution and stalls with renewal stopped. The lease lasts 500 ms. Recovery spans fault detection to peer publication. Fenced writes include stale commits and late heartbeats.

| Workers | Recovered | Duplicate commits | Stale commits rejected | Fenced writes | SHA matches | Recovery mean / p50 / p95 ms |
|---:|---:|---:|---:|---:|---:|---:|
| 4 threads (in-process) | 120/120 | 0 | 40 | 84 | 120/120 | 582.91 / 565.34 / 716.49 |

### 4. Live subprocess termination

At a post-compute, pre-commit hold on `evaluate` and `audit` jobs, the parent observes a fresh heartbeat with a peer watching, then calls `proc.kill()` on the live worker. Timing starts at confirmed process death. MTTR includes the remaining lease, polling delay, deterministic re-execution and atomic publication.

Both maxima occurred on the peer’s first recovery requiring a cold OR-Tools import. With 24 trials, nearest-rank p95 excludes the maximum, so a slow recovery can raise the mean above p95.

| Lease ms | Poll ms | Killed | Recovered | Duplicate commits | SHA matches | Reclaim mean / p50 / p95 ms | MTTR mean / p50 / p95 ms | MTTR max ms |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 250 | 20 | 24 | 24/24 | 0 | 24/24 | 256.10 / 256.20 / 262.81 | 397.70 / 336.80 / 367.44 | 1796.89 |
| 1000 | 50 | 24 | 24/24 | 0 | 24/24 | 1021.64 / 1026.16 / 1040.69 | 1171.48 / 1108.74 / 1141.50 | 2670.06 |
<!-- reqgraph-fault-benchmark:end -->
