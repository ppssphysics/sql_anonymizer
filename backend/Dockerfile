# syntax=docker/dockerfile:1
# SQL Anonymizer API (FastAPI + uvicorn). Runtime dependencies only: no tests, no build tools.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY requirements.txt .
# All dependencies ship binary wheels for this platform: no compiler is installed.
# PIP_INDEX_URL (build argument) points pip at your internal mirror if you have one.
ARG PIP_INDEX_URL=""
RUN if [ -n "$PIP_INDEX_URL" ]; then export PIP_INDEX_URL; else unset PIP_INDEX_URL; fi \
 && pip install --only-binary=:all: -r requirements.txt \
 && useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin app

COPY sqlanon ./sqlanon
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
COPY docker/entrypoint.sh ./docker/entrypoint.sh

USER 10001
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/api/healthz', timeout=2).status == 200 else 1)"]
ENTRYPOINT ["/app/docker/entrypoint.sh"]
