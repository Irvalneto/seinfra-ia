# Imagem de produção do backend (FastAPI + processador de documentos).
# Contexto de build: a raiz do repositório (precisa de harness/ e corpus/).
# O layout /app/backend, /app/harness e /app/corpus repete o do repositório:
# o código acha harness e acervo pelos caminhos relativos a seinfra/.
# Base Ubuntu 24.04 LTS: o mesmo sistema da VM, com Python 3.12 e Tesseract em português.

FROM ubuntu:24.04 AS dependencias
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3.12 python3.12-venv python3-pip ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir --break-system-packages uv==0.9.*
WORKDIR /app/backend
ENV UV_PROJECT_ENVIRONMENT=/app/backend/.venv UV_PYTHON=/usr/bin/python3.12 UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/seinfra ./seinfra
RUN uv sync --frozen --no-dev

FROM ubuntu:24.04
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3.12 tesseract-ocr tesseract-ocr-por curl ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && (userdel -r ubuntu 2>/dev/null || true) && useradd --uid 1000 --create-home seinfra \
 && mkdir -p /dados/uploads && chown -R seinfra:seinfra /dados
WORKDIR /app/backend
COPY --from=dependencias /app/backend /app/backend
COPY harness /app/harness
COPY --chown=seinfra:seinfra corpus /app/corpus
ENV PATH=/app/backend/.venv/bin:$PATH PYTHONUNBUFFERED=1 SEINFRA_UPLOADS_DIR=/dados/uploads
USER seinfra
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD curl -fsS http://127.0.0.1:8000/api/saude || exit 1
CMD ["uvicorn", "seinfra.web.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
