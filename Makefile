.PHONY: install test lint server studio-build schemas demo validate-b validate-c validate-d corpus

install:
	python -m pip install -e '.[dev,server,solver]'
	python -m pip install --no-deps -e packages/reqgraph-scenarios

schemas:
	python tooling/export_schemas.py

test:
	pytest

lint:
	ruff check packages/reqgraph-core/src packages/reqgraph-core/tests packages/reqgraph-scenarios/src packages/reqgraph-scenarios/tests apps/server

server:
	cd apps/server && python manage.py runserver 0.0.0.0:8000

studio-build:
	cd apps/studio && npm run build

demo:
	reqgraph evaluate examples/minimal/program.yaml examples/minimal/evidence.yaml

validate-b:
	python tooling/validate_milestone_b.py

validate-c:
	python tooling/validate_milestone_c.py

validate-d:
	python tooling/validate_milestone_d.py

corpus:
	python tooling/export_scenario_corpus.py
