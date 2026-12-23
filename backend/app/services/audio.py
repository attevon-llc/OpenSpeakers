"""Audio format conversion with ffmpeg."""

from __future__ import annotations

import asyncio
from pathlib import Path

# format -> (media type, ffmpeg output arguments; None = serve the WAV as it is)
FORMATS: dict[str, tuple[str, tuple[str, ...] | None]] = {
    "mp3": ("audio/mpeg", ("-c:a", "libmp3lame", "-q:a", "2", "-f", "mp3")),
    "ogg": ("audio/ogg", ("-c:a", "libvorbis", "-f", "ogg")),
    "wav": ("audio/wav", None),
    "opus": ("audio/ogg", ("-c:a", "libopus", "-f", "ogg")),
    "aac": ("audio/aac", ("-c:a", "aac", "-f", "adts")),
    "flac": ("audio/flac", ("-c:a", "flac", "-f", "flac")),
    # OpenAI's pcm: headerless 24 kHz 16-bit little-endian mono.
    "pcm": ("audio/pcm", ("-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", "-f", "s16le")),
}
TIMEOUT_SECONDS = 120


class AudioConversionError(RuntimeError):
    pass


async def convert(source: Path, output_args: tuple[str, ...]) -> bytes:
    """Convert ``source`` without blocking the event loop."""
    process = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(source),
        *output_args,
        "pipe:1",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            output, error = await process.communicate()
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode != 0:
        raise AudioConversionError(error.decode(errors="replace")[-500:])
    return output
