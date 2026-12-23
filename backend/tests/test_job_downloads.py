"""A batch's ZIP."""

from __future__ import annotations

import io
import uuid
import zipfile
from pathlib import Path

import pytest

from app.core.config import settings
from app.db.models import JobStatus, TTSJob
from tests.sqlite_app import SqliteApp


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    return SqliteApp(tmp_path, monkeypatch)


def _add(api: SqliteApp, *jobs: TTSJob) -> None:
    with api.sessions() as db:
        db.add_all(jobs)
        db.commit()


def test_batch_zip_stores_the_audio_as_it_is(api: SqliteApp) -> None:
    folder = Path(settings.AUDIO_OUTPUT_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    batch_id, ids = uuid.uuid4(), [uuid.uuid4(), uuid.uuid4()]
    jobs = []
    for job_id in ids:
        path = folder / f"{job_id}.wav"
        path.write_bytes(job_id.bytes * 100)
        jobs.append(
            TTSJob(
                id=job_id,
                model_id="kokoro",
                text="x",
                batch_id=batch_id,
                status=JobStatus.COMPLETE,
                output_path=str(path),
            )
        )
    _add(api, *jobs)

    response = api.client.get(f"/api/tts/batches/{batch_id}/zip")

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        entries = archive.infolist()
        contents = {e.filename.split("_", 1)[1]: archive.read(e) for e in entries}
    assert contents == {f"{job_id}.wav": job_id.bytes * 100 for job_id in ids}
    assert sorted(e.filename[:4] for e in entries) == ["001_", "002_"]
    assert {e.compress_type for e in entries} == {zipfile.ZIP_STORED}
