FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 \
    HF_HUB_OFFLINE=1 OTEL_SDK_DISABLED=true DO_NOT_TRACK=1 \
    HOME=/app/runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates tesseract-ocr tesseract-ocr-eng libgomp1 libopus0 libportaudio2 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt && pip check
COPY werkdialog ./werkdialog
COPY alembic ./alembic
COPY alembic.ini .
COPY data ./data
COPY benchmarks ./benchmarks
COPY scripts ./scripts
RUN mkdir -p models runtime && chown -R 10001:10001 models runtime
USER 10001:10001
EXPOSE 8040
CMD ["sh", "-ec", "python -m werkdialog.assets && alembic upgrade head && python -m werkdialog.retrieval && exec python -m werkdialog serve --host 0.0.0.0"]
