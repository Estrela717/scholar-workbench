ARG NODE_IMAGE=node:24-bookworm-slim
ARG PYTHON_IMAGE=python:3.12-slim-bookworm
FROM ${NODE_IMAGE} AS frontend
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY src ./src
COPY public ./public
COPY index.html vite.config.js ./
RUN npm run build

FROM ${PYTHON_IMAGE}
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 SCHOLAR_DATA_DIR=/app/data-national SCHOLAR_AUTO_INDEX=1
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 scholar \
    && mkdir -p /app/data-national /app/runtime \
    && chown scholar:scholar /app/data-national /app/runtime
COPY requirements.lock.txt ./
RUN pip install --disable-pip-version-check --no-cache-dir -r requirements.lock.txt && pip check
COPY requirements-rerank.txt ./
RUN pip install --disable-pip-version-check --no-cache-dir -r requirements-rerank.txt && pip check
ENV SCHOLAR_RERANK_DIR=/app/runtime/models SCHOLAR_MATH_DIR=/app/runtime/models/mfr
COPY app ./app
COPY docs/review-catalog.json docs/sample-catalog.json ./docs/
COPY tools/install_ocr.py tools/install_reranker.py tools/install_math_ocr.py ./tools/
COPY --from=frontend /src/dist ./dist
USER scholar
EXPOSE 8775
HEALTHCHECK --interval=30s --timeout=6s --start-period=35s --retries=4 \
  CMD ["python","-c","from urllib.request import urlopen; assert urlopen('http://127.0.0.1:8775/api/health',timeout=4).status==200"]
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8775","--no-proxy-headers","--no-access-log","--limit-concurrency","72"]
