.PHONY: install test lint server studio-build schemas demo validate-b validate-c

install:
	python -m pip install -e '.[dev,server,solver]'

schemas:
	python tooling/export_schemas.py

test:
	pytest

lint:
	ruff check packages/reqgraph-core/src packages/reqgraph-core/tests apps/server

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
