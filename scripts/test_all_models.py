#!/usr/bin/env python3
"""Comprehensive TTS model test script for OpenSpeakers.

Tests every registered model by submitting a TTS generation job,
polling for completion, and verifying the audio output is accessible.

Usage:
    python3 scripts/test_all_models.py
    python3 scripts/test_all_models.py --models kokoro,vibevoice
    python3 scripts/test_all_models.py --timeout 300
    python3 scripts/test_all_models.py --cloning
"""

from __future__ import annotations

import json
import mimetypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from argparse import ArgumentParser
from dataclasses import dataclass, field
from pathlib import Path

# Pin all GPU work to slot 0 (RTX A6000). Every cloning model is expected to
# run on this device; the user's GPU 1 is reserved for OpenTranscribe and
# slot 2 is reserved for vLLM. Setdefault means callers can still override
# explicitly via the environment.
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")

# ── Configuration ───────────────────────────────────────────────────────────

BASE_URL = os.environ.get("OPENSPEAKERS_API_URL", "http://localhost:8080/api")
# The server's own limit for a session, load included (MAX_GENERATION_SECONDS): a cold load from
# a network model store on a busy machine took 4.5 min of Fish's 5, so a lower one failed a healthy job.
DEFAULT_TIMEOUT = 900
POLL_INTERVAL = 3  # seconds between status polls
TEST_TEXT = "Hello, this is a comprehensive test of the text to speech system."

# Per-model test text overrides (e.g. dialogue models need [S1]/[S2] format)
MODEL_TEST_TEXT: dict[str, str] = {
    "dia-1b": "[S1] Hello, this is speaker one testing the dialogue system. [S2] And this is speaker two responding.",
}


@dataclass
class TestResult:
    model_id: str
    model_name: str
    status: str = "not_tested"  # pass, fail, timeout, skipped, no_worker
    error_message: str = ""
    duration_seconds: float = 0.0
    processing_time_ms: int = 0
    audio_accessible: bool = False
    wall_time_seconds: float = 0.0
    queue: str = ""
    notes: list[str] = field(default_factory=list)


def _http_only_opener() -> urllib.request.OpenerDirector:
    """An opener that can only speak HTTP(S): no file: or custom URL schemes."""
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.HTTPHandler,
        urllib.request.HTTPSHandler,
        urllib.request.HTTPDefaultErrorHandler,
        urllib.request.HTTPErrorProcessor,
    ):
        opener.add_handler(handler())
    return opener


HTTP_OPENER = _http_only_opener()


def api_get(path: str) -> dict | list:
    """GET request to API, returns parsed JSON."""
    url = f"{BASE_URL}{path}"
    req = urllib.request.Request(url, method="GET")
    with HTTP_OPENER.open(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def api_post(path: str, data: dict) -> dict:
    """POST request to API with JSON body, returns parsed JSON."""
    url = f"{BASE_URL}{path}"
    body = json.dumps(data).encode()
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with HTTP_OPENER.open(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def fetch_models() -> list[dict]:
    """Fetch all registered models from the API."""
    return api_get("/models")


def submit_job(model_id: str) -> str:
    """Submit a TTS job, return job_id."""
    text = MODEL_TEST_TEXT.get(model_id, TEST_TEXT)
    payload = {
        "model_id": model_id,
        "text": text,
        "language": "en",
    }
    resp = api_post("/tts/generate", payload)
    return resp["job_id"]


def poll_job(job_id: str, timeout: int) -> dict:
    """Poll job status until terminal state or timeout."""
    start = time.monotonic()
    last_status = ""
    while True:
        elapsed = time.monotonic() - start
        if elapsed > timeout:
            return {"status": "timeout", "elapsed": elapsed}

        try:
            job = api_get(f"/tts/jobs/{job_id}")
        except Exception as e:
            print(f"    [!] Poll error: {e}")
            time.sleep(POLL_INTERVAL)
            continue

        status = job.get("status", "unknown")
        if status != last_status:
            print(f"    [{elapsed:5.1f}s] Status: {status}")
            last_status = status

        if status in ("complete", "failed", "cancelled"):
            job["elapsed"] = elapsed
            return job

        time.sleep(POLL_INTERVAL)


def check_audio(job_id: str) -> bool:
    """Verify the audio file is accessible via GET (use HEAD-like approach)."""
    try:
        # Use GET but only read a small amount
        url = f"{BASE_URL}/tts/jobs/{job_id}/audio"
        req = urllib.request.Request(url, method="GET")
        with HTTP_OPENER.open(req, timeout=30) as resp:
            # Read just the first 100 bytes to confirm it's audio
            header = resp.read(100)
            # WAV files start with RIFF
            if header[:4] == b"RIFF":
                return True
            # Could be MP3 or OGG
            return len(header) > 0
    except Exception:
        return False


def test_model(model_info: dict, timeout: int) -> TestResult:
    """Run a full test cycle for one model."""
    model_id = model_info["id"]
    model_name = model_info.get("name", model_id)
    queue = model_info["queue"]

    result = TestResult(
        model_id=model_id,
        model_name=model_name,
        queue=queue,
    )

    print(f"\n{'=' * 60}")
    print(f"Testing: {model_name} ({model_id})")
    print(f"  Queue: {queue}")
    print(f"  VRAM estimate: {model_info.get('vram_gb_estimate', '?')} GB")
    print(f"  Streaming: {model_info.get('supports_streaming', False)}")
    print(f"  Voice cloning: {model_info.get('supports_voice_cloning', False)}")
    print(f"{'=' * 60}")

    wall_start = time.monotonic()

    # Submit job
    try:
        print("  Submitting TTS job...")
        job_id = submit_job(model_id)
        print(f"  Job ID: {job_id}")
    except urllib.error.HTTPError as e:
        body = e.read().decode() if hasattr(e, "read") else ""
        result.status = "fail"
        result.error_message = f"HTTP {e.code} on submit: {body}"
        result.wall_time_seconds = time.monotonic() - wall_start
        print(f"  [FAIL] Submit failed: HTTP {e.code}: {body}")
        return result
    except Exception as e:
        result.status = "fail"
        result.error_message = f"Submit error: {e}"
        result.wall_time_seconds = time.monotonic() - wall_start
        print(f"  [FAIL] Submit error: {e}")
        return result

    # Poll for completion
    print(f"  Polling for completion (timeout={timeout}s)...")
    job = poll_job(job_id, timeout)
    result.wall_time_seconds = time.monotonic() - wall_start

    status = job.get("status", "unknown")

    if status == "timeout":
        result.status = "timeout"
        result.error_message = f"Timed out after {timeout}s"
        print(f"  [TIMEOUT] Job did not complete within {timeout}s")
        return result

    if status == "complete":
        result.status = "pass"
        result.duration_seconds = job.get("duration_seconds") or 0.0
        result.processing_time_ms = job.get("processing_time_ms") or 0

        # Verify audio accessibility
        print("  Verifying audio file...")
        result.audio_accessible = check_audio(job_id)
        if result.audio_accessible:
            print(
                f"  [PASS] Audio verified (duration={result.duration_seconds:.1f}s, "
                f"processing={result.processing_time_ms}ms)"
            )
        else:
            result.status = "fail"
            result.error_message = "Job completed but audio file not accessible"
            result.notes.append("Audio file missing or unreadable")
            print("  [FAIL] Audio file not accessible")
    elif status == "failed":
        result.status = "fail"
        result.error_message = job.get("error_message", "Unknown error")
        print(f"  [FAIL] {result.error_message}")
    elif status == "cancelled":
        result.status = "fail"
        result.error_message = "Job was cancelled"
        print("  [FAIL] Job was cancelled")
    else:
        result.status = "fail"
        result.error_message = f"Unexpected status: {status}"
        print(f"  [FAIL] Unexpected status: {status}")

    return result


def print_summary(results: list[TestResult]) -> None:
    """Print a formatted summary table."""
    print(f"\n\n{'#' * 70}")
    print("#  TEST SUMMARY")
    print(f"{'#' * 70}\n")

    # Header
    print(
        f"{'Model':<25} {'Status':<12} {'Queue':<20} {'Duration':<10} {'Process':<12} {'Audio':<7} {'Wall':<8}"
    )
    print(f"{'-' * 25} {'-' * 12} {'-' * 20} {'-' * 10} {'-' * 12} {'-' * 7} {'-' * 8}")

    passed = 0
    failed = 0
    timed_out = 0
    no_worker = 0

    for r in results:
        if r.status == "pass":
            icon = "[PASS]"
            passed += 1
        elif r.status == "fail":
            icon = "[FAIL]"
            failed += 1
        elif r.status == "timeout":
            icon = "[TIME]"
            timed_out += 1
        elif r.status == "no_worker":
            icon = "[NOWR]"
            no_worker += 1
        else:
            icon = "[????]"

        dur = f"{r.duration_seconds:.1f}s" if r.duration_seconds else "-"
        proc = f"{r.processing_time_ms}ms" if r.processing_time_ms else "-"
        audio = "OK" if r.audio_accessible else "-"
        wall = f"{r.wall_time_seconds:.1f}s" if r.wall_time_seconds else "-"

        print(
            f"{r.model_name:<25} {icon:<12} {r.queue:<20} {dur:<10} {proc:<12} {audio:<7} {wall:<8}"
        )

    print(f"\n{'=' * 70}")
    print(
        f"Total: {len(results)} models | "
        f"Passed: {passed} | Failed: {failed} | Timeout: {timed_out} | No Worker: {no_worker}"
    )
    print(f"{'=' * 70}")

    # Detailed failure report
    failures = [r for r in results if r.status in ("fail", "timeout", "no_worker")]
    if failures:
        print(f"\n\n{'=' * 70}")
        print("FAILURE DETAILS")
        print(f"{'=' * 70}")
        for r in failures:
            print(f"\n  {r.model_name} ({r.model_id})")
            print(f"    Status: {r.status}")
            print(f"    Queue:  {r.queue}")
            if r.error_message:
                # Truncate very long error messages
                msg = r.error_message
                if len(msg) > 500:
                    msg = msg[:500] + "..."
                print(f"    Error:  {msg}")
            for note in r.notes:
                print(f"    Note:   {note}")


# ── Cloning round-trip mode ─────────────────────────────────────────────────
#
# `--cloning` exercises every listed model that clones (`GET /api/models`) end-to-end:
#   1) Generate one Kokoro reference clip with a known transcript.
#   2) Upload it as a VoiceProfile under each cloning model with the known
#      transcript pre-filled (so we don't depend on faster-whisper).
#   3) Submit a TTS job using that profile, poll to completion, fetch audio.
#   4) Compute speaker similarity between the Kokoro reference and the
#      cloned output via `scripts/eval_speaker_similarity.py` (or the
#      in-process module if importable).
#   5) PASS iff similarity >= CLONING_SIMILARITY_THRESHOLD.

# One Kokoro reference per language Kokoro speaks, by voice and transcript; a model whose language
# Kokoro does not speak clones from the English one. Speaker similarity across languages measures the
# transfer, not the cloning (the French F5 checkpoint scored 0.28 from English while speaking clear
# French). Each clip runs past the longest minimum a model sets (chatterbox-turbo: 5.5 s of speech).
CLONING_REFERENCES: dict[str, tuple[str, str]] = {
    "en": (
        "af_heart",
        "The quick brown fox jumps over the lazy dog. This is a test of the voice cloning system, "
        "and it should sound like the same person from the first word to the last one.",
    ),
    "fr": (
        "ff_siwis",
        "Le renard brun rapide saute par-dessus le chien paresseux. Ceci est un essai du système de "
        "clonage de voix, qui doit garder la même personne du premier au dernier mot.",
    ),
    "es": (
        "ef_dora",
        "El rápido zorro marrón salta sobre el perro perezoso. Esta es una prueba del sistema de "
        "clonación de voz, que debe sonar como la misma persona de principio a fin.",
    ),
    "it": (
        "if_sara",
        "La rapida volpe marrone salta sopra il cane pigro. Questa è una prova del sistema di "
        "clonazione della voce, che deve sembrare la stessa persona dall'inizio alla fine.",
    ),
    "ja": (
        "jf_alpha",
        "素早い茶色の狐がのろまな犬を飛び越えます。これは音声クローンの仕組みの試験で、最初から最後まで"
        "同じ人の声に聞こえるはずです。",
    ),
}
CLONING_GEN_TEXT = "Hello, this is a quick test of cloning."
CLONING_SIMILARITY_THRESHOLD = 0.4

# A model that does not speak English gets its text in its own language.
CLONING_TEXT_BY_LANGUAGE: dict[str, str] = {
    "de": "Hallo, dies ist ein kurzer Test des Klonens.",
    "es": "Hola, esta es una breve prueba de clonación.",
    "fr": "Bonjour, ceci est un court test de clonage.",
    "it": "Ciao, questa è una breve prova di clonazione.",
    "ja": "こんにちは、これは音声クローンの短いテストです。",
    "ru": "Привет, это короткая проверка клонирования голоса.",
}

# Some cloning models need their text in a special format (Dia uses [S1]/[S2]).
CLONING_TEXT_OVERRIDE: dict[str, str] = {
    "dia-1b": "[S1] Hello, this is a quick test of cloning.",
}


@dataclass
class Reference:
    path: Path
    text: str
    language: str


@dataclass
class CloningResult:
    model_id: str
    status: str = "not_tested"  # pass, fail, skipped
    similarity: float | None = None
    duration_seconds: float = 0.0
    error_message: str = ""
    voice_id: str | None = None


def api_post_multipart(path: str, *, data: dict, files: dict) -> dict:
    """POST a multipart/form-data request via the stdlib (no requests dependency).

    ``files`` is ``{name: (filename, bytes, content_type)}`` mirroring requests.
    """
    boundary = f"----openspeakers{uuid.uuid4().hex}"
    body_parts: list[bytes] = []
    for k, v in data.items():
        body_parts.append(
            (f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n').encode()
        )
    for field_name, (filename, content, ctype) in files.items():
        body_parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{field_name}"; '
                f'filename="{filename}"\r\n'
                f"Content-Type: {ctype}\r\n\r\n"
            ).encode()
        )
        body_parts.append(content)
        body_parts.append(b"\r\n")
    body_parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(body_parts)

    url = f"{BASE_URL}{path}"
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with HTTP_OPENER.open(req, timeout=60) as resp:
        return json.loads(resp.read().decode())


def api_delete(path: str) -> int:
    url = f"{BASE_URL}{path}"
    req = urllib.request.Request(url, method="DELETE")
    try:
        with HTTP_OPENER.open(req, timeout=30) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code


def download_audio(job_id: str, dest: Path) -> None:
    """Stream the generated audio to ``dest``."""
    url = f"{BASE_URL}/tts/jobs/{job_id}/audio"
    req = urllib.request.Request(url, method="GET")
    with HTTP_OPENER.open(req, timeout=60) as resp, dest.open("wb") as fh:
        shutil.copyfileobj(resp, fh)


def _chosen(model: dict, only: str, skip: str) -> bool:
    """Whether ``--models`` and ``--skip`` keep the model."""
    wanted = set(only.split(",")) if only else set()
    return (not wanted or model["id"] in wanted) and model["id"] not in set(skip.split(","))


def generation_targets(models: list[dict], only: str = "", skip: str = "") -> list[dict]:
    """The listed models that speak with a built-in voice; one that needs a saved voice is refused
    without it, so ``--cloning`` covers it."""
    return [m for m in models if not m["requires_voice"] and _chosen(m, only, skip)]


def cloning_targets(models: list[dict], only: str = "", skip: str = "") -> list[dict]:
    """The listed models that clone, narrowed by ``--models`` and ``--skip``."""
    return [m for m in models if m["supports_voice_cloning"] and _chosen(m, only, skip)]


def clone_language(model: dict) -> str:
    """The language a model is asked to speak: English when it has it."""
    languages = model["supported_languages"]
    return "en" if "en" in languages else languages[0]


def reference_language(model: dict) -> str:
    language = clone_language(model)
    return language if language in CLONING_REFERENCES else "en"


def submit_clone_job(model: dict, voice_id: str) -> str:
    """Submit a TTS job using a voice profile, return the job_id."""
    model_id = model["id"]
    language = clone_language(model)
    text = CLONING_TEXT_OVERRIDE.get(
        model_id, CLONING_TEXT_BY_LANGUAGE.get(language, CLONING_GEN_TEXT)
    )
    payload = {
        "model_id": model_id,
        "text": text,
        "language": language,
        "voice_id": voice_id,
    }
    return api_post("/tts/generate", payload)["job_id"]


def generate_kokoro_reference(language: str, timeout: int) -> Reference:
    """Synthesize the reference transcript of ``language`` with Kokoro and save it as WAV."""
    voice, text = CLONING_REFERENCES[language]
    path = Path(tempfile.gettempdir()) / f"openspeakers_ref_{language}.wav"
    print(f"\n  Generating the {language} Kokoro reference ({voice}) → {path}")
    payload = {"model_id": "kokoro", "text": text, "language": language, "voice_id": voice}
    job_id = api_post("/tts/generate", payload)["job_id"]
    job = poll_job(job_id, timeout)
    if job.get("status") != "complete":
        raise RuntimeError(
            f"Kokoro reference generation failed: status={job.get('status')} "
            f"err={job.get('error_message')}"
        )
    download_audio(job_id, path)
    print(f"  Reference WAV written: {path.stat().st_size} bytes")
    return Reference(path, text, language)


def upload_reference_as_voice(model_id: str, ref_path: Path, name: str, reference_text: str) -> str:
    """POST /api/voices with the reference WAV and, unless empty, its transcript.

    Pre-filling ``reference_text`` skips the ASR worker; an empty one makes the app transcribe.
    """
    ctype = mimetypes.guess_type(str(ref_path))[0] or "audio/wav"
    with ref_path.open("rb") as fh:
        content = fh.read()
    data = {"name": name, "model_id": model_id}
    if reference_text:
        data["reference_text"] = reference_text
    body = api_post_multipart(
        "/voices",
        data=data,
        files={"reference_audio": (ref_path.name, content, ctype)},
    )
    return body["id"]


def compute_similarity(ref: Path, gen: Path) -> float:
    """Compute speaker similarity. Prefer the in-process module; fall back
    to ``scripts/eval_speaker_similarity.py`` so this works whether we're
    running on the host or inside a container."""
    try:
        from app.eval.similarity import reference_similarity  # type: ignore[import-not-found]

        return float(reference_similarity(str(ref), str(gen)))
    except ImportError:
        pass

    script = Path(__file__).parent / "eval_speaker_similarity.py"
    proc = subprocess.run(
        [sys.executable, str(script), str(ref), str(gen)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"eval_speaker_similarity.py failed: {proc.stderr.strip() or proc.stdout!r}"
        )
    return float(proc.stdout.strip().splitlines()[-1])


def run_cloning_test(model: dict, reference: Reference, timeout: int, keep: bool) -> CloningResult:
    model_id = model["id"]
    result = CloningResult(model_id=model_id)
    print(f"\n{'=' * 60}")
    print(f"Cloning test: {model_id}")
    print(f"{'=' * 60}")

    # 1) Upload the Kokoro reference as a voice profile under this model.
    try:
        voice_id = upload_reference_as_voice(
            model_id,
            reference.path,
            name=f"clonetest-{model_id}-{uuid.uuid4().hex[:8]}",
            reference_text=reference.text,
        )
        result.voice_id = voice_id
        print(f"  Voice profile created: {voice_id}")
    except urllib.error.HTTPError as e:
        body = e.read().decode() if hasattr(e, "read") else ""
        result.status = "fail"
        result.error_message = f"voice upload HTTP {e.code}: {body}"
        print(f"  [FAIL] {result.error_message}")
        return result
    except Exception as e:
        result.status = "fail"
        result.error_message = f"voice upload error: {e}"
        print(f"  [FAIL] {result.error_message}")
        return result

    # Brief pause so clone_voice has a moment to populate extra_info — most
    # models rely on it. Not strictly required; the worker will block on
    # the lock anyway.
    time.sleep(2)

    # 2) Submit a generation job using the cloned voice.
    try:
        job_id = submit_clone_job(model, voice_id)
        print(f"  Cloning job submitted: {job_id}")
    except urllib.error.HTTPError as e:
        body = e.read().decode() if hasattr(e, "read") else ""
        result.status = "fail"
        result.error_message = f"job submit HTTP {e.code}: {body}"
        print(f"  [FAIL] {result.error_message}")
        if not keep:
            api_delete(f"/voices/{voice_id}")
        return result

    job = poll_job(job_id, timeout)
    status = job.get("status")
    if status != "complete":
        result.status = "fail"
        result.error_message = f"job ended in {status}: {job.get('error_message') or '(no msg)'}"
        print(f"  [FAIL] {result.error_message}")
        if not keep:
            api_delete(f"/voices/{voice_id}")
        return result
    result.duration_seconds = float(job.get("duration_seconds") or 0.0)

    # 3) Download the audio and score it against the reference.
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        gen_path = Path(tf.name)
    try:
        download_audio(job_id, gen_path)
        print(f"  Generated audio: {gen_path} ({gen_path.stat().st_size} bytes)")

        try:
            score = compute_similarity(reference.path, gen_path)
        except Exception as e:
            result.status = "fail"
            result.error_message = f"similarity scoring failed: {e}"
            print(f"  [FAIL] {result.error_message}")
            return result

        result.similarity = score
        if score >= CLONING_SIMILARITY_THRESHOLD:
            result.status = "pass"
            print(f"  [PASS] similarity={score:.3f} (>= {CLONING_SIMILARITY_THRESHOLD})")
        else:
            result.status = "fail"
            result.error_message = (
                f"similarity {score:.3f} below threshold {CLONING_SIMILARITY_THRESHOLD}"
            )
            print(f"  [FAIL] {result.error_message}")
    finally:
        gen_path.unlink(missing_ok=True)
        if not keep and result.voice_id:
            api_delete(f"/voices/{result.voice_id}")

    return result


def print_cloning_summary(results: list[CloningResult]) -> None:
    print(f"\n\n{'#' * 70}")
    print("#  CLONING SUMMARY")
    print(f"{'#' * 70}\n")
    print(f"{'Model':<20} {'Duration':<12} {'Similarity':<12} {'Result':<8}")
    print(f"{'-' * 20} {'-' * 12} {'-' * 12} {'-' * 8}")
    for r in results:
        sim_str = f"{r.similarity:.3f}" if r.similarity is not None else "-"
        dur = f"{r.duration_seconds:.1f}s" if r.duration_seconds else "-"
        verdict = "PASS" if r.status == "pass" else "FAIL"
        print(f"{r.model_id:<20} {dur:<12} {sim_str:<12} {verdict:<8}")
        if r.status != "pass" and r.error_message:
            print(f"    -> {r.error_message}")
    passed = sum(1 for r in results if r.status == "pass")
    total = len(results)
    print(
        f"\n{passed}/{total} cloning models passed "
        f"(threshold: similarity >= {CLONING_SIMILARITY_THRESHOLD})."
    )


def run_cloning_suite(args) -> int:
    """Drive the cloning round-trip for every listed model that clones.

    Returns process exit code (0 = all pass, 1 = any fail).
    """
    print("OpenSpeakers Cloning Round-Trip Suite")
    print(f"{'=' * 40}")
    print(f"API Base: {BASE_URL}")
    print(f"CUDA_VISIBLE_DEVICES={os.environ.get('CUDA_VISIBLE_DEVICES', '?')}")
    print(f"References: Kokoro in {', '.join(CLONING_REFERENCES)}; English for other languages")
    print(f"Generation text: {CLONING_GEN_TEXT!r}")
    print(f"Threshold: similarity >= {CLONING_SIMILARITY_THRESHOLD}")

    try:
        models = fetch_models()
    except (OSError, ValueError) as e:  # unreachable, or not the JSON API
        print(f"FATAL: Cannot reach API at {BASE_URL}: {e}")
        return 1
    targets = cloning_targets(models, args.models, args.skip)
    if not targets:
        print("No cloning models selected after filtering.")
        return 0
    print(f"Cloning targets: {[m['id'] for m in targets]}")

    # Each language's Kokoro reference is made once, before the first model that needs it.
    references: dict[str, Reference] = {}
    for language in dict.fromkeys(reference_language(m) for m in targets):
        try:
            references[language] = generate_kokoro_reference(language, args.timeout)
        except Exception as e:
            print(f"FATAL: cannot generate the {language} Kokoro reference clip: {e}")
            return 1

    results: list[CloningResult] = []
    for i, model in enumerate(targets, 1):
        print(f"\n[{i}/{len(targets)}] ", end="")
        reference = references[reference_language(model)]
        results.append(run_cloning_test(model, reference, args.timeout, args.keep))
        if i < len(targets):
            print("\n  Waiting 5s before next model...")
            time.sleep(5)

    print_cloning_summary(results)
    return 0 if all(r.status == "pass" for r in results) else 1


def main() -> None:
    parser = ArgumentParser(description="Test all OpenSpeakers TTS models")
    parser.add_argument(
        "--models",
        type=str,
        default="",
        help="Comma-separated list of model IDs to test (default: all)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"Timeout per model in seconds (default: {DEFAULT_TIMEOUT})",
    )
    parser.add_argument(
        "--skip", type=str, default="", help="Comma-separated list of model IDs to skip"
    )
    parser.add_argument(
        "--cloning",
        action="store_true",
        help="Run cloning round-trip tests across every listed model that clones, "
        "with speaker-similarity assertions (>= "
        f"{CLONING_SIMILARITY_THRESHOLD}).",
    )
    parser.add_argument(
        "--keep",
        action="store_true",
        help="In --cloning mode, skip cleanup of generated voice profiles.",
    )
    args = parser.parse_args()

    if args.cloning:
        sys.exit(run_cloning_suite(args))

    print("OpenSpeakers TTS Model Test Suite")
    print(f"{'=' * 40}")
    print(f"API Base: {BASE_URL}")
    print(f"Timeout per model: {args.timeout}s")
    print(f"Test text: {TEST_TEXT!r}")

    # Fetch models
    print("\nFetching registered models...")
    try:
        models = fetch_models()
    except Exception as e:
        print(f"FATAL: Cannot reach API at {BASE_URL}: {e}")
        sys.exit(1)

    print(f"Found {len(models)} registered models:")
    for m in models:
        print(f"  - {m['name']:25s} ({m['id']:20s}) queue={m['queue']}")

    voiced = [m["id"] for m in models if m["requires_voice"]]
    models = generation_targets(models, args.models, args.skip)
    print(f"\nTesting {len(models)} models: {[m['id'] for m in models]}")
    if voiced:
        print(f"Need a saved voice, so tested by --cloning instead: {voiced}")

    # Test each model sequentially
    results: list[TestResult] = []
    total = len(models)

    for i, model_info in enumerate(models, 1):
        print(f"\n[{i}/{total}] ", end="")
        result = test_model(model_info, args.timeout)
        results.append(result)

        # Brief pause between models to let GPU settle
        if i < total:
            print("\n  Waiting 5s before next model...")
            time.sleep(5)

    print_summary(results)

    # Exit code: 0 if all pass, 1 if any fail
    any_fail = any(r.status in ("fail", "timeout") for r in results)
    sys.exit(1 if any_fail else 0)


if __name__ == "__main__":
    main()
