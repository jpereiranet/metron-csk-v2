FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    METRON_CSK_VOCAB_PATH=/app/knowledge/vocabularies/camera_calibration.state_vars.yaml \
    METRON_CSK_BUNDLE_PATH=/app/knowledge/releases/m9_multiapp_bundle.json

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app_src/src /app/src
COPY app_src/pyproject.toml /app/pyproject.toml
COPY app_src/knowledge /app/knowledge
COPY app_src/db /app/db
COPY app_src/schemas /app/schemas

RUN pip install --no-cache-dir --no-deps -e /app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/v1/health || exit 1

CMD ["uvicorn", "metron_csk.api.server:create_app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8000"]
