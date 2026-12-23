# API image: no ML stack, the API never loads a model.
# Stages: base (OS packages, user, the locked runtime packages), dev (adds requirements-dev.txt; the
# development overlay selects it and mounts the code, tests and configs) and runtime (the default: base
# plus the code, and nothing else from the build context).
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14 AS base

ENV PYTHONUNBUFFERED=1
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 --user-group appuser

# Dependencies are locked: scripts/lock-worker-requirements.sh.
RUN --mount=type=bind,source=requirements.lock,target=/tmp/requirements.lock \
    pip install --no-cache-dir --no-deps -r /tmp/requirements.lock
RUN mkdir -p /app/audio_output && chown appuser:appuser /app /app/audio_output

EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]

FROM base AS dev
# git: tests of the repository guards create scratch repositories.
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
# requirements-dev.txt constrains itself to the requirements.lock beside it.
COPY requirements.lock requirements.txt requirements-dev.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements-dev.txt
# The overlay mounts the checkout at /repo. Tests resolve this link, so the repository around backend/
# (scripts, installer, compose files) is beside them as on the host.
RUN ln -s /repo/backend/tests /app/tests
USER 1000

FROM base AS runtime
COPY --chown=appuser:appuser alembic.ini ./
COPY --chown=appuser:appuser alembic ./alembic
COPY --chown=appuser:appuser app ./app
RUN --mount=type=bind,from=configs,target=/tmp/configs cp -R /tmp/configs /app/configs
USER 1000
