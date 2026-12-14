FROM python:3.11-slim

WORKDIR /app
RUN pip install --no-cache-dir uv

COPY pyproject.toml README.md ./
COPY src ./src
COPY servers ./servers
COPY config ./config
COPY data/sample_documents ./data/sample_documents
COPY scripts ./scripts

RUN uv sync --no-dev
EXPOSE 8000

CMD ["uv", "run", "--no-sync", "uvicorn", "scripts.run_api:app", "--host", "0.0.0.0", "--port", "8000"]
