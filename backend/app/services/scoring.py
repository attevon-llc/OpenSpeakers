"""Score an uploaded clip against a saved voice, on the worker that has the speaker model."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.registry import queue_for
from app.db.models import VoiceProfile
from app.services.speech import SpeechError
from app.services.uploads import save_upload
from app.tasks.eval_tasks import reference_similarity

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 60


def score_upload(db: Session, voice_id: uuid.UUID, upload: UploadFile) -> float:
    """Speaker similarity of the upload and the voice's reference.

    Blocks until the worker answers: call it through ``core.waits.run_waiting``.
    """
    profile = db.get(VoiceProfile, voice_id)
    if not profile:
        raise SpeechError(404, "Voice profile not found")
    reference = profile.reference_audio_path
    db.rollback()  # the connection goes back to the pool for the wait

    # The worker reads the clip from the shared audio volume.
    folder = Path(settings.AUDIO_OUTPUT_DIR).resolve() / "voices"
    folder.mkdir(parents=True, exist_ok=True)
    sample = save_upload(upload, folder / f"test_{uuid.uuid4().hex}", settings.MAX_UPLOAD_MB)
    try:
        pending = reference_similarity.apply_async(
            args=[reference, str(sample)], queue=queue_for("kokoro")
        )
        return pending.get(timeout=_TIMEOUT_SECONDS)
    except Exception as exc:  # timeout, broker or the worker's own error
        logger.warning("Similarity test of voice %s failed: %s", voice_id, exc)
        raise SpeechError(503, "Speaker scoring is not available") from exc
    finally:
        sample.unlink(missing_ok=True)
