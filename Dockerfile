FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.12-slim-bookworm
RUN useradd --create-home --uid 1000 agora && install -d -o agora -g agora /data
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 DATABASE_PATH=/data/forum.db
USER agora
VOLUME /data
EXPOSE 8700
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --start-interval=1s \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8700/api/health', timeout=2)"]
# The timeout keeps open pages (event connections) from holding up the shutdown.
CMD ["uvicorn", "--factory", "agora.web.app:create_app", "--host", "0.0.0.0", "--port", "8700", \
     "--timeout-graceful-shutdown", "2", "--no-access-log"]
