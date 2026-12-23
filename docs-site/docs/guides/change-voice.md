---
description: Say a recording in a saved voice, or replace words in a recording.
---

# Change voice

The **Change voice** page (`/convert`) starts from a recording of up to 30 seconds, which you upload
or record. It has two modes.

## Convert voice

The recording is said again in one of your saved voices.

1. Add the recording.
2. Choose a model that supports conversion (Chatterbox or CosyVoice 2) and a saved voice.
3. Press **Convert**.

## Edit words

Replace some words in a recording and keep the rest. This mode uses F5-TTS.

1. Add the recording and press **Find the words**. The transcriber needs `worker-asr` and the `asr`
   model.
2. Select the first and the last word to replace.
3. Type the new words and press **Replace words**.

Both modes need the model's [weights](../getting-started/download-models.md) and its
[worker](../models/overview.md).

## From the API

`POST /api/tts/convert` and `POST /api/tts/edit`. See the
[API overview](../api-reference/overview.md).
