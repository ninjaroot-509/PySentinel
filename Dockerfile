FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9.18 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY api.py alerts.py ./
USER 65532
CMD [".venv/bin/uvicorn","api:app","--host","0.0.0.0","--port","8000","--ws-max-size","4096"]
