# Deployment

## Local development

```bash
python -m pip install -e '.[dev,server,solver]'
python -m pip install --no-deps -e packages/reqgraph-scenarios
cd apps/server && python manage.py runserver
cd apps/studio && npm install && npm run dev
```

## Container deployment

```bash
docker compose up --build
```

The Studio is available on port 8080 and the API on port 8000. Persisted operation and Django SQLite files live in the `reqgraph-data` volume.

Important environment variables:

```text
REQGRAPH_SECRET_KEY
REQGRAPH_DEBUG
REQGRAPH_ALLOWED_HOSTS
REQGRAPH_CORS_ORIGINS
REQGRAPH_DJANGO_DB
REQGRAPH_RUNTIME_DB
REQGRAPH_RUNTIME_WORKERS
REQGRAPH_MAX_REQUEST_BYTES
REQGRAPH_MAX_ARTIFACT_BYTES
```

The provided deployment is suitable for a single-host demonstration and controlled internal use. A multi-host production deployment should replace SQLite and the local worker pool while preserving operation contracts.
