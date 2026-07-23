# Security policy

## Supported versions

Security fixes are provided for the latest stable 1.x release.

## Reporting

Do not open a public issue for a suspected vulnerability involving data exposure, authorization bypass, dependency compromise, or remote execution. Send a private report to the repository owner with reproduction steps, affected versions, and impact.

## Security boundaries

ReqGraph core is a deterministic data-processing library and does not execute user-provided code. The authoring formats are typed JSON or YAML and intentionally omit arbitrary expression execution.

The included Django server is a reference application. It does not implement tenant authentication or authorization and must not be exposed to untrusted users without an owning application's access-control layer. The local SQLite worker is single-host infrastructure, not a distributed security boundary.

Operational controls include request-size limits, artifact-size limits, explicit CORS origins, request IDs, secure response headers, bounded workers, and non-root containers.
