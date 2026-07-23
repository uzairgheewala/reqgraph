# ReqGraph — Milestone B

ReqGraph is a framework-independent semantic engine for compiling, inspecting, allocating, and explaining versioned academic requirement programs.

Milestone B extends the Milestone A author → compile → visualize → evaluate loop with a correctness-oriented allocation layer:

- versioned allocation-problem and solution artifacts;
- deterministic greedy baseline with decision traces;
- bounded exhaustive correctness oracle;
- minimum-cost maximum matching with alternating-path reassignment;
- optional general CP-SAT backend;
- explicit backend capability assessments;
- independent solution validation;
- semantic objective vectors and deterministic tie-breaking;
- solver comparison and divergence reports;
- Studio solver laboratory with assignment overlays.

## Quick start

### Python and server

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\\Scripts\\activate
pip install -e '.[dev,server,solver]'
pytest
```

The `solver` extra installs OR-Tools. Without it, matching and bounded exhaustive solving remain operational, while CP-SAT reports an explicit unsupported capability.

### Django API

```bash
cd apps/server
python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

### Studio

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

reqgraph solve \
  examples/adversarial/alternating-path-program.yaml \
  examples/adversarial/alternating-path-evidence.yaml \
  --backend auto

reqgraph compare \
  examples/adversarial/alternating-path-program.yaml \
  examples/adversarial/alternating-path-evidence.yaml
```

## Solver authority model

- `greedy` is intentionally non-authoritative and useful for counterexamples and playback;
- `exhaustive` is exact within configured state/time bounds;
- `matching` is exact inside its declared all-of/unit-demand capability region;
- `cp_sat` is the general finite solver when OR-Tools is installed;
- `auto` never silently chooses greedy.

Every primary solution is independently revalidated before being surfaced as a valid run.

See `docs/MILESTONE_A.md` for the semantic evaluator foundation and `docs/MILESTONE_B.md` for the allocation implementation.


## Validation

The delivered Milestone B delta was validated with 39 passing core tests, bounded matching/exhaustive parity across 673 nonempty graphs up to 3×3, all 13 schema exports, both milestone validation scripts, CLI solve/compare smoke tests, Python byte-compilation, and TypeScript/TSX transpilation. Optional OR-Tools and Django runtime tests remain dependency-gated when those packages are absent.

