# Contributing to ReqGraph

ReqGraph treats semantic correctness as the primary contribution criterion.

## Development setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev,server,solver]'
python -m pip install --no-deps -e packages/reqgraph-scenarios
cd apps/studio && npm install
```

## Pull-request expectations

A semantic change should include:

- typed models and validation;
- normalization and capability behavior;
- solver support or an explicit unsupported assessment;
- independent validation;
- explanation facts;
- tests and at least one scenario kernel;
- exported schema updates;
- compatibility review;
- documentation or an ADR when architectural behavior changes.

Do not update generated schemas or corpus files by hand. Run the exporters and commit their output.

## Commands

```bash
make check
make lint
make typecheck
make studio-build
make build
```

Generated failures should be shrunk before becoming permanent regression fixtures.
