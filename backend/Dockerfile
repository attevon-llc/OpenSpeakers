# API image: no ML stack, the API never loads a model.
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14

ENV PYTHONUNBUFFERED=1
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 --user-group appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=appuser:appuser . .
# The project's version files, beside /app as in the repository; a test compares the app with them.
RUN --mount=type=bind,from=project,source=pyproject.toml,target=/tmp/pyproject.toml \
    --mount=type=bind,from=project,source=VERSION,target=/tmp/VERSION \
    cp /tmp/pyproject.toml /tmp/VERSION /
RUN --mount=type=bind,from=configs,target=/tmp/configs cp -R /tmp/configs /app/configs
RUN mkdir -p /app/audio_output && chown appuser:appuser /app /app/audio_output

USER 1000
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
