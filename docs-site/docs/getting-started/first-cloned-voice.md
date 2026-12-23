---
description: Save a voice from a short recording and speak with it.
---

# First cloned voice

You need a cloning model, the transcriber and its worker. F5-TTS is a small one:

```bash
./scripts/download-models.sh --models f5-tts,asr,scoring
docker compose up -d --build worker-f5 worker-asr
docker compose restart
```

With published images, leave out `--build`.

## Save the voice

1. Open **Voices** and choose **Clone a voice**.
2. Add an audio file (WAV, MP3, FLAC, M4A or OGG, up to 50 MB) or record one. Recording in the
   browser needs HTTPS or `localhost`.
3. Name the voice and pick **F5-TTS** as the model. Leave the transcript empty to have it written
   for you, or type it.
4. Press **Save voice**. Open the voice to check the transcript and fix wrong words.

Use 5 to 12 seconds of clean speech from one person, without music or reverb. Longer references are
cut at a sentence end to the model's limit.

## Speak with it

Open **Speech**, pick F5-TTS and the saved voice, type some text and generate. The result shows a
**Voice match** score: about 0.5 and above reads as the same speaker, below 0.3 the clone failed.

More in [Voice library and cloning](../guides/voice-cloning.md).

Only clone voices you have permission to use.
