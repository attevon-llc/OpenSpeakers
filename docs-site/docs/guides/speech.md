---
description: Text to speech, short or as a script with several speakers.
---

# Speech

The **Speech** page (`/tts`) turns text into audio. It has two modes.

<Screenshot name="tts.png" alt="The speech page: model picker, voice picker, text box and audio player" caption="Speech (version 0.2; the current interface differs)" />

## Short

One voice, one piece of text of up to 4096 characters.

1. Pick a model and a voice. The voice list holds the model's built-in voices and your saved voices.
2. Type the text.
3. Press **Generate speech** (Ctrl+Enter, or Cmd+Enter on a Mac).

The controls on the page depend on the model: language, speed, pitch, output format (WAV, MP3 or
OGG), a seed and model-specific settings appear only where the model supports them. Some models read
inline tags such as emotion or laughter markers; the page shows them as buttons that insert the tag.

Audio from models that stream starts playing while it is generated.

## Script

Long text or a conversation, produced as one audio file: up to 4 speakers, 500 turns and 20,000
characters in all.

Add turns by hand, or paste a script:

```text
Ada: Hello, and welcome.
[S2] Thanks for having me.
```

Lines written as `Name: text` or `[S2] text` keep their speakers. Other text becomes one turn per
paragraph. Each speaker picks a voice, and the page states the chosen model's rule: some models need
a saved voice for every speaker, and some can invent only a limited number of voices.

VibeVoice 1.5B and 7B and Fish Audio voice up to four speakers in one call, Dia two. Other models
generate the script turn by turn and join the parts.

## Text length

Long text is split at sentence ends into pieces the model can handle, and the audio is joined. One
seed is used across the pieces.

## Cancelling

A queued job can be cancelled outright. A running job is marked cancelled and its audio is
discarded.

## From the API

`POST /api/tts/generate` for short text and `POST /api/tts/script` for scripts. See the
[API overview](../api-reference/overview.md).
