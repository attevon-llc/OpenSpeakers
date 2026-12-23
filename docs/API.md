# API for other apps and agents

The `/v1` endpoints follow OpenAI's audio API, so most OpenAI clients work by changing the base URL
to `http://<host>:8080/v1`. Full schemas are in Swagger at `/docs` (`/openapi.json`).

```bash
export BASE=http://localhost:8080
export API_TOKEN=...   # the server's .env value, if it has one
```

## Authentication

When the server sets `API_TOKEN`, every `/v1` request needs `Authorization: Bearer <token>`. The
setup script and the offline installer generate one in the server's `.env`. While it is empty (the
default in a build from source), `/v1` is open and clients may send any key. `/api` is never
authenticated.

## Speech: `POST /v1/audio/speech`

```bash
curl "$BASE/v1/audio/speech" \
  -H "Authorization: Bearer $API_TOKEN" -H 'Content-Type: application/json' \
  -d '{"model":"tts-1","voice":"alloy","input":"Hello world"}' -o speech.mp3
```

The request is answered when the audio is ready.

| Field | Default | Notes |
| ------- | --------- | ------- |
| `model` | `tts-1` | A model id or alias from `/v1/models`: `tts-1` is Kokoro, `tts-1-hd` Orpheus, `tts-1-nano` F5-TTS |
| `input` | required | Up to 20,000 characters; long text is split at sentence ends and joined |
| `voice` | `alloy` | OpenAI voice name, built-in voice, or a saved voice's id or name |
| `response_format` | `mp3` | `mp3`, `wav`, `opus`, `aac`, `flac`, `pcm` |
| `speed` | `1.0` | Models apply 0.5 to 2.0 |
| `language` | the voice's | BCP-47 code |
| `extra` | `{}` | Model-specific settings; see `params` in `GET /api/models` |
| `keep_alive` | idle timeout | `-1` keep loaded, `0` unload after, or `"5m"` |

`stream_format` accepts only `audio`; server-sent events are not supported. A saved voice works with every
cloning model it fits (`works_with` and `unfit` in `GET /api/voices`); one that does not fit answers 400
with the reason. An alias whose model cannot use the voice, such as `tts-1`, takes the model the voice
was saved with, else another that can.

A request waits at most `OPENAI_WAIT_SECONDS` (default 300), then answers 504 and cancels the job. The
first request for a model also waits for it to load. Errors use OpenAI's shape:
`{"error": {"message": "...", "type": "..."}}`.

## Voices and models

```bash
curl -H "Authorization: Bearer $API_TOKEN" "$BASE/v1/models"        # ids, aliases, abilities, loaded or not
curl -H "Authorization: Bearer $API_TOKEN" "$BASE/v1/models/tts-1"
curl -H "Authorization: Bearer $API_TOKEN" "$BASE/v1/audio/models"  # the list Open WebUI reads
curl -H "Authorization: Bearer $API_TOKEN" "$BASE/v1/audio/voices"  # OpenAI names, saved and built-in voices
curl -H "Authorization: Bearer $API_TOKEN" "$BASE/v1/status"        # load state and GPU of every model
```

A model is usable only while its worker runs. Speech, load, cloning and transcription requests whose
worker is not running answer 503, `The <name> worker is not running`; `/v1/status` marks the model
`available: false` with that `reason`, and `/api/models` reports it as `offline`. A worker that stops
is noticed within 30 seconds.

## Transcription: `POST /v1/audio/transcriptions`

```bash
curl "$BASE/v1/audio/transcriptions" -H "Authorization: Bearer $API_TOKEN" \
  -F file=@recording.wav -F model=whisper-1 -F response_format=verbose_json
```

`response_format` is `json` (default), `text` or `verbose_json` (segments and word times). Optional
`language` and `prompt`. Uploads are limited to 50 MB.

## Beyond `/v1`

These `/api` routes have no token; use them on a trusted network.

Save a cloned voice, then use its name as `voice` above:

```bash
curl "$BASE/api/voices" -F name=narrator -F model_id=qwen3-tts -F reference_audio=@clip.wav
```

Multi-speaker or long-form speech, one to four speakers, as an async job:

```bash
curl "$BASE/api/tts/script" -H 'Content-Type: application/json' -d '{
  "model_id": "vibevoice-1.5b",
  "speakers": [{"voice_id": "narrator"}, {"voice_id": "guest"}],
  "turns": [{"speaker": 0, "text": "Welcome."}, {"speaker": 1, "text": "Thanks."}]
}'
curl "$BASE/api/tts/jobs/<job_id>"                 # status: pending, running, complete, failed, cancelled
curl "$BASE/api/tts/jobs/<job_id>/audio" -o out.wav
```

Progress events are also sent on the WebSocket `/ws/jobs/{job_id}`.
