# Benchmark methodology

ReqGraph measures the audit pipeline as a sequence of semantic stages rather than one opaque wall-clock number.

## Measurement rules

1. Warmup iterations are excluded from the report.
2. Every measured iteration performs a complete audit and independent solution validation.
3. The result retains audit status, selected backend, trace ID, and semantic fingerprint.
4. Stage durations are aggregated when a stage is invoked more than once.
5. Reports use minimum, median, mean, p95, maximum, and population standard deviation.
6. Release gates compare medians relatively because CI and developer hardware differ.
7. Correctness and compatibility tests are mandatory regardless of benchmark results.

## Complexity descriptors

Scenario and allocation artifacts already expose requirement count, evidence count, eligibility edges, connected components, topology, and estimated state count. Benchmark metadata should retain the scenario IDs and tags used so changes can be interpreted against semantic structure.

## Running suites

```bash
python tooling/run_benchmarks.py benchmarks/suites/smoke.yaml
python tooling/run_benchmarks.py benchmarks/suites/solver-core.yaml --output candidate.json
python tooling/compare_benchmarks.py baseline.json candidate.json --threshold-percent 20
```

A regression means the candidate median is more than the configured percentage slower than the baseline for the same case and stage. Missing cases or stages are reported separately rather than guessed.


## Worker recovery

The [SQLite WAL worker benchmark](../BENCHMARKS.md) covers throughput, conflicting submissions, stale workers and live process termination. The [trial records](../benchmarks/fault_injection_results.json) include clock readings and unrounded samples. Run `python benchmarks/run_fault_benchmark.py --quick` for a temporary smoke run. Omit `--quick` to regenerate the full report and README section.
