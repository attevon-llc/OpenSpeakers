---
description: Generate your first audio in the web UI and with curl.
---

# First speech

This needs `kokoro` [downloaded](download-models.md) and `worker-kokoro` running.

## In the web UI

1. Open `http://localhost:5200`. You land on **Speech**.
2. Pick **Kokoro 82M** as the model and choose a voice.
3. Type some text.
4. Press **Generate speech**, or Ctrl+Enter (Cmd+Enter on a Mac).

The first request loads the model, so it takes longer than the next ones. The audio plays when it is
ready and stays in **History**.

## With curl

The OpenAI-compatible endpoint answers with the audio itself:

```bash
curl http://localhost:8080/v1/audio/speech \
  -H 'Content-Type: application/json' \
  -d '{"model":"tts-1","voice":"alloy","input":"Hello world"}' \
  -o speech.mp3
```

`tts-1` is an alias for Kokoro. If the server sets `API_TOKEN`, add
`-H "Authorization: Bearer $API_TOKEN"`. See
[OpenAI-compatible API](../api-reference/openai-compatible.md).

## If Kokoro is not listed

The model is listed only when its weights are in the model store the containers mount. Check the
folder shown on the **Settings** page, then restart with `docker compose restart`. More in
[Troubleshooting](../operations/troubleshooting.md).
