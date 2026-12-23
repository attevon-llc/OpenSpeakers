"""Scoring keeps voiceprints in the database, never in files (eval_tasks); the backfill imports old ones.

The speaker model is faked: a reference clip (anything under voices/) gets one vector and a job's
output another, and every call is counted.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from sqlalchemy import func, select

from app.core.config import settings
from app.db import embeddings
from app.db.models import JobEmbedding, JobStatus, TTSJob, VoiceEmbedding, VoiceProfile
from app.eval import similarity
from app.tasks import eval_tasks
from tests.sqlite_app import SqliteApp

ENCODER = similarity.ENCODER


def _unit(seed: int) -> np.ndarray:
    vector = np.random.default_rng(seed).standard_normal(192).astype(np.float32)
    return vector / np.linalg.norm(vector)


REFERENCE, OUTPUT = _unit(1), _unit(2)


class Embedder:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[str] = []
        self.fail = fail

    def __call__(self, path: str | Path) -> np.ndarray:
        self.calls.append(str(path))
        if self.fail:
            raise similarity.SimilarityError("decode failed")
        return REFERENCE if "voices" in Path(path).parts else OUTPUT


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    return SqliteApp(tmp_path, monkeypatch)


@pytest.fixture
def embedder(monkeypatch: pytest.MonkeyPatch) -> Embedder:
    fake = Embedder()
    monkeypatch.setattr(similarity, "speaker_embedding", fake)
    return fake


def _audio_dir() -> Path:
    return Path(settings.AUDIO_OUTPUT_DIR)


def _wav(path: Path, seconds: float = 4.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    t = np.arange(int(16000 * seconds)) / 16000
    sf.write(path, (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), 16000)
    return path


def _voice(api: SqliteApp, embedding_path: str | None = None) -> uuid.UUID:
    voice_id = uuid.uuid4()
    reference = _wav(_audio_dir() / "voices" / f"{voice_id}.wav")
    with api.sessions() as db:
        db.add(
            VoiceProfile(
                id=voice_id,
                name="Ada",
                model_id="chatterbox",
                reference_audio_path=str(reference),
                embedding_path=embedding_path,
            )
        )
        db.commit()
    return voice_id


def _job(api: SqliteApp, voice_id: uuid.UUID | None) -> uuid.UUID:
    job_id = uuid.uuid4()
    output = _wav(_audio_dir() / "jobs" / f"{job_id}.wav")
    with api.sessions() as db:
        db.add(
            TTSJob(
                id=job_id,
                model_id="chatterbox",
                text="Hello.",
                voice_profile_id=voice_id,
                status=JobStatus.COMPLETE,
                output_path=str(output),
            )
        )
        db.commit()
    return job_id


def _count(api: SqliteApp, table: type) -> int:
    with api.sessions() as db:
        return int(db.scalar(select(func.count()).select_from(table)) or 0)


def _score(api: SqliteApp, job_id: uuid.UUID) -> float | None:
    with api.sessions() as db:
        job = db.get(TTSJob, job_id)
        assert job is not None
        return job.speaker_similarity


def _profile(api: SqliteApp, voice_id: uuid.UUID) -> VoiceProfile:
    with api.sessions() as db:
        profile = db.get(VoiceProfile, voice_id)
        assert profile is not None
        db.expunge(profile)
        return profile


def test_a_first_job_stores_both_voiceprints_and_writes_no_file(
    api: SqliteApp, embedder: Embedder
) -> None:
    job_id = _job(api, _voice(api))
    eval_tasks.compute_similarity(str(job_id))
    assert len(embedder.calls) == 2
    assert _count(api, VoiceEmbedding) == 1
    assert _count(api, JobEmbedding) == 1
    assert _score(api, job_id) == pytest.approx(float(np.dot(REFERENCE, OUTPUT)), abs=1e-6)
    assert not list(_audio_dir().rglob("*.npy"))
    assert not (_audio_dir() / "voices" / "_embed").exists()


def test_a_second_job_reads_the_voices_voiceprint_from_the_database(
    api: SqliteApp, embedder: Embedder
) -> None:
    voice_id = _voice(api)
    eval_tasks.compute_similarity(str(_job(api, voice_id)))
    embedder.calls.clear()
    second = _job(api, voice_id)
    eval_tasks.compute_similarity(str(second))
    assert len(embedder.calls) == 1 and "jobs" in Path(embedder.calls[0]).parts
    assert _count(api, JobEmbedding) == 2
    assert _score(api, second) == pytest.approx(float(np.dot(REFERENCE, OUTPUT)), abs=1e-6)


def test_a_job_without_a_voice_is_skipped(api: SqliteApp, embedder: Embedder) -> None:
    job_id = _job(api, None)
    eval_tasks.compute_similarity(str(job_id))
    assert embedder.calls == []
    assert _score(api, job_id) is None
    assert _count(api, JobEmbedding) == 0


def test_a_failed_embedding_leaves_the_score_empty(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(similarity, "speaker_embedding", Embedder(fail=True))
    job_id = _job(api, _voice(api))
    eval_tasks.compute_similarity(str(job_id))
    assert _score(api, job_id) is None
    assert _count(api, VoiceEmbedding) == _count(api, JobEmbedding) == 0


def test_the_backfill_imports_a_valid_npy_and_stops_naming_it(
    api: SqliteApp, embedder: Embedder, tmp_path: Path
) -> None:
    npy = tmp_path / "old.npy"
    np.save(npy, _unit(7))
    voice_id = _voice(api, embedding_path=str(npy))
    assert eval_tasks.backfill_voiceprints() == 1
    assert embedder.calls == []
    with api.sessions() as db:
        stored = embeddings.get_voice(db, voice_id, ENCODER)
    assert stored is not None
    np.testing.assert_allclose(stored, _unit(7), atol=1e-7)
    profile = _profile(api, voice_id)
    assert profile.embedding_path is None
    assert profile.reference_speech_seconds == pytest.approx(4.0, abs=0.1)
    assert npy.exists(), "old files are removed by the owner, never by the backfill"


@pytest.mark.parametrize("bad", [np.ones(192) * 0.5, _unit(3)[:100]])
def test_the_backfill_recomputes_a_wrong_npy(
    api: SqliteApp, embedder: Embedder, tmp_path: Path, bad: np.ndarray
) -> None:
    npy = tmp_path / "old.npy"
    np.save(npy, bad.astype(np.float32))
    voice_id = _voice(api, embedding_path=str(npy))
    eval_tasks.backfill_voiceprints()
    assert len(embedder.calls) == 1
    with api.sessions() as db:
        np.testing.assert_allclose(embeddings.get_voice(db, voice_id, ENCODER), REFERENCE)
    assert _profile(api, voice_id).embedding_path is None


def test_the_backfill_leaves_a_clone_artefact_alone(api: SqliteApp, embedder: Embedder) -> None:
    voice_id = _voice(api, embedding_path="/models/clone/ada.pt")
    eval_tasks.backfill_voiceprints()
    assert len(embedder.calls) == 1
    assert _profile(api, voice_id).embedding_path == "/models/clone/ada.pt"
    assert _count(api, VoiceEmbedding) == 1


def test_the_backfill_is_idempotent(api: SqliteApp, embedder: Embedder) -> None:
    _voice(api)
    assert eval_tasks.backfill_voiceprints() == 1
    embedder.calls.clear()
    assert eval_tasks.backfill_voiceprints() == 0
    assert embedder.calls == []
    assert _count(api, VoiceEmbedding) == 1


def test_embed_voice_gives_a_new_voice_its_voiceprint_and_speech_length(
    api: SqliteApp, embedder: Embedder
) -> None:
    voice_id = _voice(api)
    eval_tasks.embed_voice(str(voice_id))
    assert len(embedder.calls) == 1
    assert _count(api, VoiceEmbedding) == 1
    assert _profile(api, voice_id).reference_speech_seconds == pytest.approx(4.0, abs=0.1)
