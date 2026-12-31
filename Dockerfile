FROM node:22-bookworm-slim AS dashboard
WORKDIR /dashboard
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm test && npm run build

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/matplotlib PATH="/app/.venv/bin:$PATH"
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir uv==0.11.28
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache
COPY pitwall/ pitwall/
COPY data/ data/
COPY models/ models/
COPY --from=dashboard /dashboard/dist frontend/dist
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --start-period=90s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready',timeout=3)"
CMD ["python","-m","uvicorn","pitwall.api.production:app","--host","0.0.0.0","--port","8000","--no-proxy-headers","--limit-concurrency","64","--timeout-keep-alive","5"]
