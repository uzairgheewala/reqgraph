# Migrating from 0.4.0 to 1.0.0

ReqGraph 1.0 retains Milestone D's public `v1` semantic contracts and adds optional operational fields and new artifact schemas.

## Package versions

```text
reqgraph            0.4.0 → 1.0.0
reqgraph-scenarios  0.4.0 → 1.0.0
Studio              0.4.0 → 1.0.0
```

## AuditResult

`AuditResult` now includes optional `trace_bundle`. Existing consumers that ignore unknown optional fields require no change. Strict generated clients should regenerate from `audit-result.v1.json`.

## New schemas

The release adds trace, benchmark, compatibility, durable execution, and scenario benchmark suite contracts. No 0.4.0 schema was removed.

## Server configuration

Development defaults remain available, but deployment should now provide an explicit secret, host list, CORS origins, runtime database path, and artifact/request limits.
