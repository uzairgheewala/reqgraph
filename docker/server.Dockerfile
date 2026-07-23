FROM python:3.13-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -e '.[server,solver]' && pip install --no-cache-dir --no-deps -e packages/reqgraph-scenarios
EXPOSE 8000
