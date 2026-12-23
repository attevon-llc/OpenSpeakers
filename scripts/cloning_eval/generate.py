"""Make the source clips and clones through the running API and record them in a manifest."""

from __future__ import annotations

import time
import urllib.error
import uuid
from pathlib import Path

import numpy as np
import soundfile as sf
import test_all_models as api  # scripts/ is on PYTHONPATH (run.sh)

# Speaker -> Kokoro preset voice: two female, two male.
SOURCES = {
    "female-us": "en-female-1",
    "male-us": "en-male-1",
    "female-gb": "en-female-2",
    "male-gb": "en-male-2",
}
# The first text is the clip that gets cloned (under Dia's 10 s); the others are same-speaker pairs.
SOURCE_TEXTS = (
    "The harbour was quiet this morning, and the fishing boats rocked gently beside the old pier.",
    "Please remember to bring your library card when you return the books on Thursday afternoon.",
    "Engineers measured the bridge twice before they agreed that the repairs could begin.",
)
# Appended to the first clip for models with a reference_min_seconds. Not one of SOURCE_TEXTS, so
# the same-speaker calibration clips stay independent of the reference.
EXTRA_REFERENCE_TEXT = (
    "Later that week the weather turned, and we stayed indoors to read by the fire."
)
CLONE_TEXT = (
    "My neighbour planted three apple trees in the garden, and every autumn we share the fruit."
)
# What a failed call to the API can raise; recorded against the clip, the run goes on.
API_ERRORS = (urllib.error.URLError, OSError, RuntimeError, KeyError, ValueError)


def _speak(model_id: str, text: str, voice_id: str, dest: Path, timeout: int) -> None:
    payload = {"model_id": model_id, "text": text, "voice_id": voice_id, "language": "en"}
    job_id = api.api_post("/tts/generate", payload)["job_id"]
    job = api.poll_job(job_id, timeout)
    if job.get("status") != "complete":
        raise RuntimeError(f"job {job.get('status')}: {job.get('error_message') or '(no message)'}")
    api.download_audio(job_id, dest)


def _upload_and_transcribe(
    model_id: str, clip: Path, timeout: int, voices: list[str]
) -> tuple[str, str | None, str]:
    """Save the clip as a voice with no transcript; return (voice id, transcript, ASR status).

    The new id is also appended to ``voices`` at once, so the caller can always delete it.
    """
    name = f"cloneeval-{clip.stem}-{uuid.uuid4().hex[:8]}"
    voice_id = api.upload_reference_as_voice(model_id, clip, name, reference_text="")
    voices.append(voice_id)
    deadline = time.monotonic() + timeout
    while True:
        profile = api.api_get(f"/voices/{voice_id}")
        status = profile["reference_text_status"]
        if status != "pending" or time.monotonic() > deadline:
            return voice_id, profile.get("reference_text"), status
        time.sleep(api.POLL_INTERVAL)


def _transcribe(clip: Path) -> str:
    """Plain transcription: saving the clone as a voice would be refused when it is too short."""
    body = api.api_post_multipart(
        "/transcriptions",
        data={},
        files={"file": (clip.name, clip.read_bytes(), "audio/wav")},
    )
    return body["text"]


def make_sources(work: Path, timeout: int) -> dict:
    """Kokoro clips per speaker. A failure here ends the run: nothing can be calibrated."""
    sources = {}
    for speaker, voice in SOURCES.items():
        clips = []
        for index, text in enumerate(SOURCE_TEXTS):
            clip = work / f"source-{speaker}-{index}.wav"
            _speak("kokoro", text, voice, clip, timeout)
            clips.append(clip.name)
        sources[speaker] = {
            "voice": voice,
            "reference": clips[0],
            "same_speaker": clips[1:],
            "text": SOURCE_TEXTS[0],
        }
    return sources


def add_long_references(work: Path, sources: dict, timeout: int) -> None:
    """Give every speaker a second, longer reference: the first clip followed by one more."""
    for speaker, source in sources.items():
        extra = work / f"source-{speaker}-extra.wav"
        _speak("kokoro", EXTRA_REFERENCE_TEXT, source["voice"], extra, timeout)
        first, rate = sf.read(work / source["reference"], dtype="float32")
        second, _ = sf.read(extra, dtype="float32")
        long = work / f"source-{speaker}-long.wav"
        sf.write(long, np.concatenate([first, second]), rate)
        source["long_reference"] = long.name


def make_clone(
    work: Path,
    model_id: str,
    speaker: str,
    source: dict,
    timeout: int,
    asr_timeout: int,
    long_reference: bool = False,
) -> dict:
    """Clone one source with one model, then have the app transcribe the result."""
    needs_tag = api.CLONING_TEXT_OVERRIDE.get(model_id, "").startswith("[S1]")
    text = f"[S1] {CLONE_TEXT}" if needs_tag else CLONE_TEXT
    clone = {"model": model_id, "source": speaker, "text": CLONE_TEXT, "audio": None}
    reference, clone["reference_text"] = source["reference"], source["text"]
    if long_reference:
        reference = source["long_reference"]
        clone["reference_text"] = f"{source['text']} {EXTRA_REFERENCE_TEXT}"
    clip = work / f"clone-{model_id}-{speaker}.wav"
    voices: list[str] = []
    try:
        voice_id, transcript, status = _upload_and_transcribe(
            model_id, work / reference, asr_timeout, voices
        )
        clone.update(source_transcript=transcript, source_transcript_status=status)
        _speak(model_id, text, voice_id, clip, timeout)
        clone["audio"] = clip.name
        clone["transcript"] = _transcribe(clip)
    except API_ERRORS as exc:
        clone["error"] = f"{type(exc).__name__}: {exc}"
        print(f"  [ERROR] {model_id}/{speaker}: {clone['error']}")
    finally:
        for voice_id in voices:
            api.api_delete(f"/voices/{voice_id}")
    return clone


def default_models() -> list[str]:
    """Every listed model that clones and speaks English, the language of the source texts."""
    listed = api.cloning_targets(api.fetch_models())
    return [m["id"] for m in listed if "en" in m["supported_languages"]]


def generate(work: Path, models: list[str], timeout: int, asr_timeout: int) -> dict:
    """Return the manifest: every source clip and one clone per (model, speaker)."""
    for old in [*work.glob("source-*.wav"), *work.glob("clone-*.wav")]:
        old.unlink()
    sources = make_sources(work, timeout)
    need_long = {m["id"] for m in api.api_get("/models") if m.get("reference_min_seconds")}
    if need_long & set(models):
        add_long_references(work, sources, timeout)
    clones = [
        make_clone(work, model_id, speaker, source, timeout, asr_timeout, model_id in need_long)
        for model_id in models
        for speaker, source in sources.items()
    ]
    return {"sources": sources, "clones": clones}
