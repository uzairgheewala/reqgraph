FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -e '.[server,solver]' \
    && pip install --no-cache-dir --no-deps -e packages/reqgraph-scenarios \
    && useradd --create-home --uid 10001 reqgraph \
    && mkdir -p /data \
    && chown -R reqgraph:reqgraph /app /data
USER reqgraph
ENV REQGRAPH_DJANGO_DB=/data/django.sqlite3 \
    REQGRAPH_RUNTIME_DB=/data/runtime.sqlite3 \
    REQGRAPH_DEBUG=0 \
    REQGRAPH_ALLOWED_HOSTS=server,localhost,127.0.0.1 \
    REQGRAPH_CORS_ORIGINS=http://localhost:5173,http://localhost:8080
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--chdir", "apps/server", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "2", "--timeout", "120", "--access-logfile", "-"]
