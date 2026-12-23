"""app.db.embeddings on PostgreSQL: put, get, upsert replaces, rows go with their voice or job."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import embeddings
from app.db.models import JobEmbedding, TTSJob, VoiceEmbedding, VoiceProfile
from app.eval.similarity import cosine_similarity
from tests.db_fixtures import migrated_session

pytestmark = pytest.mark.db

ENCODER = "speechbrain/spkrec-ecapa-voxceleb"


@pytest.fixture
def db() -> Iterator[Session]:
    with migrated_session() as session:
        yield session


def _unit(seed: int) -> np.ndarray:
    vector = np.random.default_rng(seed).standard_normal(192).astype(np.float32)
    return vector / np.linalg.norm(vector)


def _voice(db: Session, name: str = "Ada") -> VoiceProfile:
    profile = VoiceProfile(name=name, model_id="kokoro", reference_audio_path=f"/x/{name}.wav")
    db.add(profile)
    db.commit()
    return profile


def test_put_then_get_returns_the_same_float32_vector(db: Session) -> None:
    voice = _voice(db)
    embeddings.put_voice(db, voice.id, ENCODER, _unit(1))
    db.commit()
    stored = embeddings.get_voice(db, voice.id, ENCODER)
    assert stored is not None and stored.dtype == np.float32
    np.testing.assert_allclose(stored, _unit(1), atol=1e-7)


def test_get_is_none_for_another_encoder_or_voice(db: Session) -> None:
    voice = _voice(db)
    embeddings.put_voice(db, voice.id, ENCODER, _unit(1))
    db.commit()
    assert embeddings.get_voice(db, voice.id, "another/encoder") is None
    assert embeddings.get_voice(db, uuid.uuid4(), ENCODER) is None


def test_put_again_replaces_the_row(db: Session) -> None:
    voice = _voice(db)
    embeddings.put_voice(db, voice.id, ENCODER, _unit(1))
    embeddings.put_voice(db, voice.id, ENCODER, _unit(2))
    db.commit()
    assert db.scalar(select(func.count()).select_from(VoiceEmbedding)) == 1
    np.testing.assert_allclose(embeddings.get_voice(db, voice.id, ENCODER), _unit(2), atol=1e-7)


def test_deleting_a_voice_deletes_its_voiceprint(db: Session) -> None:
    voice = _voice(db)
    embeddings.put_voice(db, voice.id, ENCODER, _unit(1))
    db.commit()
    db.delete(voice)
    db.commit()
    assert db.scalar(select(func.count()).select_from(VoiceEmbedding)) == 0


def test_job_voiceprint_upserts_and_goes_with_its_job(db: Session) -> None:
    job = TTSJob(model_id="kokoro", text="hi")
    db.add(job)
    db.commit()
    embeddings.put_job(db, job.id, ENCODER, _unit(3))
    embeddings.put_job(db, job.id, ENCODER, _unit(4))
    db.commit()
    rows = db.scalars(select(JobEmbedding.embedding)).all()
    assert len(rows) == 1
    np.testing.assert_allclose(np.asarray(rows[0], dtype=np.float32), _unit(4), atol=1e-7)
    db.delete(job)
    db.commit()
    assert db.scalar(select(func.count()).select_from(JobEmbedding)) == 0


def test_voices_without_voiceprint_lists_only_those(db: Session) -> None:
    done, todo = _voice(db, "done"), _voice(db, "todo")
    embeddings.put_voice(db, done.id, ENCODER, _unit(1))
    db.commit()
    assert [v.id for v in embeddings.voices_without_voiceprint(db, ENCODER)] == [todo.id]


def test_nearest_voices_orders_by_cosine_and_excludes_the_voice(db: Session) -> None:
    me, near, far = _voice(db, "me"), _voice(db, "near"), _voice(db, "far")
    base = _unit(1)
    other = _unit(9)
    close = base + 0.1 * other
    embeddings.put_voice(db, me.id, ENCODER, base)
    embeddings.put_voice(db, near.id, ENCODER, close / np.linalg.norm(close))
    embeddings.put_voice(db, far.id, ENCODER, other)
    embeddings.put_voice(db, _voice(db, "other encoder").id, "another/encoder", base)
    db.commit()
    matches = embeddings.nearest_voices(db, base, ENCODER, 5, me.id)
    assert [m.name for m in matches] == ["near", "far"]
    expected = float(np.dot(base, close / np.linalg.norm(close)))
    assert matches[0].similarity == pytest.approx(expected, abs=1e-5)


def test_a_score_from_the_stored_voiceprint_equals_the_npy_files(
    db: Session, tmp_path: Path
) -> None:
    """The control for moving the cache: the same vector, so the same score, to 1e-6."""
    voice = _voice(db)
    reference, output = _unit(5), _unit(6)
    np.save(tmp_path / "ref.npy", reference)
    embeddings.put_voice(db, voice.id, ENCODER, reference)
    db.commit()
    from_file = cosine_similarity(np.load(tmp_path / "ref.npy").astype(np.float32), output)
    from_db = cosine_similarity(embeddings.get_voice(db, voice.id, ENCODER), output)
    assert abs(from_db - from_file) <= 1e-6
