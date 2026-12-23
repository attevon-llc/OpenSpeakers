"""Turn one job into model calls: a single call, or several whose audio is joined.

Long text is split to the model's ``max_chunk_chars``. A script goes to the model's native
multi-speaker generation where it has one, else it is spoken turn by turn.
"""

from __future__ import annotations

import base64
import io
import wave
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import cast

import numpy as np

from app.core.registry import ModelSpec
from app.models.base import GenerateRequest, SpeakerVoice, TTSModelBase
from app.services import stitch
from app.services.script import (
    Turn,
    native_chunks,
    split_marked,
    split_text,
    split_turns,
    two_speaker_clip,
)


class Cancelled(Exception):
    pass


@dataclass
class Call:
    speaker: int
    request: GenerateRequest
    turns: list[Turn] | None = None  # set for a native multi-speaker call
    voices: list[SpeakerVoice] = field(default_factory=list)


def plan_text(model: TTSModelBase, spec: ModelSpec, request: GenerateRequest) -> list[Call]:
    """A single-voice job."""
    split = split_marked if getattr(model, "dialogue_format", "") else split_text
    return [
        Call(0, replace(request, text=piece)) for piece in split(request.text, spec.max_chunk_chars)
    ]


def _native_call(chunk: list[Turn], speakers: list[GenerateRequest]) -> Call:
    """One multi-speaker call. With saved voices the chunk's speakers are renumbered in order
    of appearance, because the models pair reference N with speaker N."""
    voices: list[SpeakerVoice] = []
    turns = chunk
    if speakers[chunk[0][0]].voice_id:
        order = list(dict.fromkeys(speaker for speaker, _ in chunk))
        turns = [(order.index(speaker), text) for speaker, text in chunk]
        voices = [
            SpeakerVoice(
                # services.script.voice_error: every speaker has a voice, or none has.
                cast(str, speakers[s].voice_id),
                speakers[s].extra.get("ref_text", ""),
                tuple(speakers[s].extra.get("extra_references", ())),
            )
            for s in order
        ]
    return Call(chunk[0][0], replace(speakers[chunk[0][0]], voice_id=None), turns, voices)


def plan_script(spec: ModelSpec, turns: list[Turn], speakers: list[GenerateRequest]) -> list[Call]:
    """``speakers`` holds each speaker's request without text."""
    voiced = any(s.voice_id for s in speakers)
    if spec.native_speakers and not spec.native_voices and two_speaker_clip(speakers):
        # two_speaker_clip holds only for a saved voice.
        clip = SpeakerVoice(cast(str, speakers[0].voice_id), speakers[0].extra["ref_text"])
        bare = replace(speakers[0], voice_id=None)
        chunks = native_chunks(turns, spec.max_chunk_chars, spec.native_speakers)
        return [Call(chunk[0][0], bare, chunk, [clip]) for chunk in chunks]
    if spec.native_speakers and len(speakers) > 1 and (spec.native_voices or not voiced):
        chunks = native_chunks(turns, spec.max_chunk_chars, spec.native_speakers)
        return [_native_call(chunk, speakers) for chunk in chunks]
    return [
        Call(speaker, replace(speakers[speaker], text=piece))
        for speaker, piece in split_turns(turns, spec.max_chunk_chars)
    ]


def _pcm_wav(pcm: bytes, rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return buffer.getvalue()


def run(
    model: TTSModelBase,
    calls: list[Call],
    *,
    publish: Callable[[dict], None],
    part_done: Callable[[int, int], None],
) -> tuple[bytes, float, str]:
    """Return (audio, seconds, format). ``part_done`` may raise Cancelled."""
    streaming = getattr(model, "supports_streaming", False)
    rate = getattr(model, "stream_sample_rate", 24000)
    chunk_index = 0

    def emit(pcm16: bytes) -> None:
        nonlocal chunk_index
        publish(
            {
                "type": "audio_chunk",
                "chunk_data": base64.b64encode(pcm16).decode("ascii"),
                "chunk_index": chunk_index,
                "sample_rate": rate,
            }
        )
        chunk_index += 1

    # Speaker by speaker unless streaming: a model may have to swap weights between voices.
    order: Sequence[int] = range(len(calls))
    if not streaming:
        order = sorted(order, key=lambda i: calls[i].speaker)

    parts: dict[int, stitch.Part] = {}
    for done, index in enumerate(order, 1):
        call = calls[index]
        if streaming and call.turns is None:
            if index:
                gap = stitch.silence(call.speaker != calls[index - 1].speaker, rate)
                emit(gap.astype(np.int16).tobytes())
            chunks = []
            for pcm16 in model.stream_generate(call.request):
                chunks.append(pcm16)
                emit(pcm16)
            samples = np.frombuffer(b"".join(chunks), np.int16).astype(np.float32) / 32768
            if len(calls) == 1:
                pcm = b"".join(chunks)
                part_done(done, len(calls))
                return _pcm_wav(pcm, rate), len(pcm) / 2 / rate, "wav"
            parts[index] = stitch.Part(call.speaker, samples, rate)
        else:
            if call.turns is None:
                result = model.generate(call.request)
            else:
                result = model.generate_dialogue(call.turns, call.voices, call.request)
            if len(calls) == 1:
                part_done(done, 1)
                return result.audio_bytes, result.duration_seconds, result.format
            parts[index] = stitch.Part(call.speaker, *stitch.decode(result.audio_bytes))
        part_done(done, len(calls))

    native = calls[0].turns is not None
    several = len({c.speaker for c in calls}) > 1
    in_order = [parts[index] for index in range(len(calls))]
    audio, seconds, _rate = stitch.join(in_order, match_levels=several and not native)
    return audio, seconds, "wav"
