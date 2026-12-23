---
description: Save voices from short recordings, with transcripts and reference length rules.
---

# Voice library and cloning

A saved voice is a short reference recording, its transcript and a name. It can be used with every
cloning model it fits.

Only clone voices you have permission to use.

## Save a voice

Open **Voices** (`/clone`) and choose **Clone a voice**.

- Audio: WAV, MP3, FLAC, M4A or OGG, up to `MAX_UPLOAD_MB` (50 MB unless you change it), or a
  recording made in the browser. Browsers allow recording only over HTTPS or on `localhost`.
- Name: up to 128 characters.
- Model: the model the voice is saved for.
- Transcript: optional. Left empty, it is written by the transcriber.

You can also turn a finished result into a voice with **Save this voice**: its audio becomes the
reference and its text the transcript.

<Screenshot name="clone.png" alt="The voice cloning page: reference upload form and the list of saved voices" caption="Voices (version 0.2; the current interface differs)" />

## Reference recordings

Use clean speech from one person, without music, noise or reverb.

| Model | Longest reference used | Notes |
| --- | --- | --- |
| VibeVoice 1.5B and 7B | 60 s | At least 3 s |
| Qwen3 TTS | 30 s | |
| Chatterbox and Chatterbox Multilingual | 30 s | |
| Chatterbox Turbo | 30 s | At least 5.5 s |
| CosyVoice 2 | 30 s | |
| Fish Audio S2-Pro | 15 s | Needs the transcript |
| F5-TTS and its language checkpoints | 12 s | |
| Dia | 10 s | Needs the transcript |

A longer recording is cut at a sentence end, with its transcript cut to match. Silence at the ends
does not count towards a minimum.

## Transcripts

The transcriber is faster-whisper on the `worker-asr` container. Check the result and fix wrong
words: a transcript you typed is never overwritten. In the voice's panel you can save the text,
transcribe again and see the timestamps.

To type every transcript yourself, set `AUTO_TRANSCRIBE_REFERENCES=false`.

## The voice panel

Open a voice to:

- use it on the Speech page, and see which models it works with;
- rename it or edit its transcript;
- add more clips of the same voice (up to 5, each at most 15 s) for models that clone from several
  clips, such as Fish Audio;
- generate a test sentence;
- delete it.

The list has search, a model filter and multi-select delete.

## Voice match score

A cloned result shows a **Voice match** score: the cosine similarity of ECAPA speaker embeddings of
the result and the reference, computed on the CPU by `worker-kokoro`. About 0.5 and above reads as
the same speaker; below 0.3 means the clone failed. It needs the `scoring` model.

**History** can sort by this score.

## Where voices are stored

Reference audio is kept in `AUDIO_OUTPUT_DIR` and the voice records in PostgreSQL. Back up both: see
[Backup and restore](../operations/backup-restore.md).
