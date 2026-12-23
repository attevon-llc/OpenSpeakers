"""Each voiceprint and job-list query uses its index at the size the product must hold (database.md).

The tables are filled in SQL (20,000 voiceprints, 100,000 jobs), ANALYZEd, and each query's own SQL,
captured while the code runs it, is EXPLAINed as the planner would run it: sequential scans stay
allowed, so a plan that picks one fails.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import numpy as np
import pytest
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.api.endpoints.tts import list_jobs
from app.api.endpoints.voices import _attach_similarity_stats
from app.db import embeddings
from app.db.models import VoiceProfile
from tests.db_fixtures import migrated_session

pytestmark = pytest.mark.db

ENCODER = "speechbrain/spkrec-ecapa-voxceleb"
VOICES = 20_000
JOBS = 100_000


@pytest.fixture(scope="module")
def db() -> Iterator[Session]:
    with migrated_session() as session:
        session.execute(
            text(
                "INSERT INTO voice_profiles (id, name, model_id, reference_audio_path, tags)"
                " SELECT gen_random_uuid(), 'voice ' || i, 'kokoro', '/x/' || i || '.wav', '[]'"
                " FROM generate_series(1, :n) AS i"
            ),
            {"n": VOICES},
        )
        # Random unit vectors; the inner reference to the row makes each one different.
        session.execute(
            text(
                "INSERT INTO voice_embeddings (voice_profile_id, encoder, embedding)"
                " SELECT v.id, :e, l2_normalize((SELECT array_agg(random() - 0.5)"
                "   FROM generate_series(1, 192) WHERE v.id IS NOT NULL)::vector)"
                " FROM voice_profiles v"
            ),
            {"e": ENCODER},
        )
        # Jobs spread over 1,000 voices, 100 each.
        session.execute(
            text(
                "INSERT INTO tts_jobs (id, model_id, text, status, voice_profile_id,"
                "   speaker_similarity, created_at)"
                " SELECT gen_random_uuid(), 'kokoro', 'line ' || i, 'complete', v.id,"
                "   random(), now() - i * interval '1 minute'"
                " FROM generate_series(1, :n) AS i"
                " JOIN (SELECT id, row_number() OVER (ORDER BY name) - 1 AS k FROM voice_profiles)"
                "   AS v ON v.k = i % 1000"
            ),
            {"n": JOBS},
        )
        session.execute(
            text(
                "INSERT INTO job_embeddings (job_id, encoder, embedding)"
                " SELECT j.id, :e, l2_normalize((SELECT array_agg(random() - 0.5)"
                "   FROM generate_series(1, 192) WHERE j.id IS NOT NULL)::vector)"
                " FROM tts_jobs j LIMIT 20000"
            ),
            {"e": ENCODER},
        )
        session.commit()
        for table in ("voice_profiles", "voice_embeddings", "tts_jobs", "job_embeddings"):
            session.execute(text(f"ANALYZE {table}"))
        yield session


@contextmanager
def _captured(db: Session) -> Iterator[list[tuple[str, Any]]]:
    seen: list[tuple[str, Any]] = []
    connection = db.connection()

    def grab(_conn: Any, _cursor: Any, statement: str, params: Any, _ctx: Any, _many: bool) -> None:
        seen.append((statement, params))

    event.listen(connection, "before_cursor_execute", grab)
    try:
        yield seen
    finally:
        event.remove(connection, "before_cursor_execute", grab)


def _plan(db: Session, call: Callable[[], object], marker: str) -> str:
    """The JSON plan of the statement ``call`` ran that contains ``marker``."""
    with _captured(db) as seen:
        call()
    statements = [(s, p) for s, p in seen if marker in s]
    assert statements, f"no statement containing {marker!r} ran"
    return _explain(db, *statements[-1])


def _explain(db: Session, statement: str, params: Any) -> str:
    raw = db.connection().connection.dbapi_connection
    assert raw is not None
    with raw.cursor() as cursor:
        cursor.execute("EXPLAIN (FORMAT JSON) " + statement, params)
        row = cursor.fetchone()
    db.rollback()
    assert row is not None
    return json.dumps(row[0])


def _nodes(plan: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []

    def walk(node: dict[str, Any]) -> None:
        found.append(node)
        for child in node.get("Plans", []):
            walk(child)

    walk(json.loads(plan)[0]["Plan"])
    return found


def _seq_scans(plan: str) -> set[str]:
    return {n["Relation Name"] for n in _nodes(plan) if n["Node Type"] == "Seq Scan"}


def _a_voice(db: Session) -> VoiceProfile:
    profile = db.query(VoiceProfile).order_by(VoiceProfile.name).first()
    assert profile is not None
    return profile


def test_nearest_voices_uses_the_vchordrq_index(db: Session) -> None:
    me = _a_voice(db).id
    query = np.random.default_rng(0).standard_normal(192).astype(np.float32)
    plan = _plan(db, lambda: embeddings.nearest_voices(db, query, ENCODER, 5, me), "<=>")
    assert "ix_voice_embeddings_embedding" in plan
    assert "voice_embeddings" not in _seq_scans(plan)


def test_get_voice_uses_the_unique_key(db: Session) -> None:
    me = _a_voice(db).id
    plan = _plan(db, lambda: embeddings.get_voice(db, me, ENCODER), "voice_embeddings")
    assert "voice_embeddings_voice_profile_id_encoder_key" in plan
    assert not _seq_scans(plan)


def test_backfill_anti_join_reads_voiceprints_by_index_or_once(db: Session) -> None:
    plan = _plan(db, lambda: embeddings.voices_without_voiceprint(db, ENCODER), "NOT (EXISTS")
    joins = {n["Node Type"] + ":" + n.get("Join Type", "") for n in _nodes(plan)}
    by_index = "voice_embeddings_voice_profile_id_encoder_key" in plan
    assert by_index or "Hash Join:Anti" in joins, plan
    # Never a scan of voice_embeddings repeated per voice (a correlated SubPlan).
    assert not any(n.get("Parent Relationship") == "SubPlan" for n in _nodes(plan)), plan


def test_job_voiceprint_foreign_key_is_served_by_its_unique_index(db: Session) -> None:
    """The cascade of a job delete looks up job_embeddings by job_id."""
    job_id = db.scalar(text("SELECT job_id FROM job_embeddings LIMIT 1"))
    plan = _explain(db, "SELECT 1 FROM job_embeddings WHERE job_id = %s", (job_id,))
    assert "job_embeddings_job_id_encoder_key" in plan
    assert not _seq_scans(plan)


def test_job_list_first_page_reads_the_order_index_without_sorting(db: Session) -> None:
    def first_page() -> None:
        list_jobs(page=1, page_size=20, model_id=None, status=None, search=None, db=db)

    plan = _plan(db, first_page, "ORDER BY")
    assert "ix_tts_jobs_created_at_id" in plan
    assert "Sort" not in {n["Node Type"] for n in _nodes(plan)}
    assert "tts_jobs" not in _seq_scans(plan)


def test_voice_similarity_aggregate_uses_the_job_voice_index(db: Session) -> None:
    profiles = db.query(VoiceProfile).order_by(VoiceProfile.name).limit(45).all()
    plan = _plan(db, lambda: _attach_similarity_stats(profiles, db), "avg(")
    assert "ix_tts_jobs_voice_profile_id" in plan
    assert "tts_jobs" not in _seq_scans(plan)


def test_unlinking_a_deleted_voices_jobs_uses_the_job_voice_index(db: Session) -> None:
    voice = uuid.uuid4()
    plan = _explain(
        db, "UPDATE tts_jobs SET voice_profile_id = NULL WHERE voice_profile_id = %s", (voice,)
    )
    assert "ix_tts_jobs_voice_profile_id" in plan
    assert "tts_jobs" not in _seq_scans(plan)
