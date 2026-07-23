# ReqGraph benchmark suites

Benchmark reports separate parsing/compilation, policy resolution, exception application, eligibility construction, allocation construction, solving, contribution accounting, explanation construction, and certificate construction.

Run a suite:

```bash
python tooling/run_benchmarks.py benchmarks/suites/smoke.yaml --output benchmarks/reports/smoke.json
```

Compare two reports:

```bash
python tooling/compare_benchmarks.py baseline.json candidate.json --threshold-percent 20
```

The default CI policy is relative rather than an absolute millisecond ceiling. A candidate median is marked regressed when it exceeds the corresponding baseline median by more than the configured percentage. Correctness, certificate validity, and backend agreement are checked separately and always take precedence over latency.
