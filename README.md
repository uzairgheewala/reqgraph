# ReqGraph — Milestone A

ReqGraph is a framework-independent semantic engine for compiling, inspecting, and directly evaluating versioned academic requirement programs. Milestone A implements the complete first vertical slice:

- canonical identifiers, diagnostics, provenance, serialization, and fingerprints;
- typed requirement IR with composition, selectors, groups, counts, and credit thresholds;
- compiler pipeline with structural and semantic validation, symbol resolution, normalization, and capability extraction;
- raw and canonical evidence models with repeat resolution;
- three-valued eligibility graphs (`ELIGIBLE`, `INELIGIBLE`, `UNKNOWN`);
- direct evaluation for uncontested cases with structured explanations;
- explicit `ALLOCATION_REQUIRED` safety boundary for contested evidence;
- Django JSON API;
- React/TypeScript Studio with YAML editors, requirement/evidence graph, diagnostics, normalized IR, eligibility, and outcomes.

## Quick start

### 1. Python

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\\Scripts\\activate
pip install -e '.[dev,server]'
pytest
```

### 2. Server

```bash
cd apps/server
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

### 3. Studio

```bash
cd apps/studio
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` to Django on port 8000.

## CLI

```bash
reqgraph compile examples/minimal/program.yaml
reqgraph evaluate examples/minimal/program.yaml examples/minimal/evidence.yaml
```

## Safety boundary

Milestone A does **not** allocate contested evidence. If one canonical evidence item is simultaneously eligible for multiple consuming requirements that must all be considered, the result is `INDETERMINATE` with diagnostic `EVAL-W001: ALLOCATION_REQUIRED`. Milestone B will replace this boundary with greedy, exhaustive, matching, and CP-SAT backends.

See `docs/MILESTONE_A.md` for phase-by-phase details and acceptance commands.
