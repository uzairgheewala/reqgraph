.PHONY: install test lint server studio-build schemas demo

install:
	python -m pip install -e '.[dev,server]'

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
