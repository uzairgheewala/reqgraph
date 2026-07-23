.PHONY: install test coverage lint typecheck server studio-build schemas demo validate-b validate-c validate-d validate-e corpus benchmark compatibility build check release-check

install:
	python -m pip install -e '.[dev,server,solver]'
	python -m pip install --no-deps -e packages/reqgraph-scenarios

schemas:
	python tooling/export_schemas.py

corpus:
	python tooling/export_scenario_corpus.py

test:
	pytest

coverage:
	pytest --cov=reqgraph --cov=reqgraph_scenarios --cov-report=term-missing

lint:
	ruff check packages/reqgraph-core/src packages/reqgraph-core/tests packages/reqgraph-scenarios/src packages/reqgraph-scenarios/tests apps/server tooling

typecheck:
	mypy packages/reqgraph-core/src packages/reqgraph-scenarios/src
	cd apps/studio && npm run typecheck

server:
	cd apps/server && python manage.py runserver 0.0.0.0:8000

studio-build:
	cd apps/studio && npm run build

demo:
	reqgraph evaluate examples/minimal/program.yaml examples/minimal/evidence.yaml

benchmark:
	python tooling/run_benchmarks.py benchmarks/suites/smoke.yaml

compatibility:
	python tooling/check_schema_compatibility.py

validate-b:
	python tooling/validate_milestone_b.py

validate-c:
	python tooling/validate_milestone_c.py

validate-d:
	python tooling/validate_milestone_d.py

validate-e:
	python tooling/validate_milestone_e.py

build:
	python -m build
	(cd packages/reqgraph-scenarios && python -m build)

check: schemas corpus test compatibility validate-b validate-c validate-d validate-e

release-check: check lint typecheck studio-build build
	twine check dist/* packages/reqgraph-scenarios/dist/*
