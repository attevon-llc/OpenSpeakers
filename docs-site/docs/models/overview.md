---
description: Every model in the registry, with memory needs, languages and licences.
---

# Models

`configs/models.yaml` is the one model registry: 11 default models and 17 optional ones. A
model is listed in the app only when it is enabled, allowed by `ENABLED_MODELS` and its weights are
in the [model store](../configuration/model-store.md). Restart after downloading new weights.

GPU memory figures are the registry's estimates. Language codes are those the registry lists.

## Default models

`./scripts/download-models.sh` without `--models` downloads these.

| Id | Good for | Worker | GPU memory | Languages | Cloning | Streaming | Licence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `kokoro` | Live replies with built-in voices | `worker-kokoro` | 0.5 GB | en, fr, ja, zh, hi, pt, it, es | no | no | Apache-2.0 |
| `vibevoice` | Low-latency streaming with preset voices | `worker` | 4.5 GB | en, de, fr, es, it, pt, nl, pl, ja, ko | no | yes | MIT (1) |
| `vibevoice-1.5b` | Long multi-speaker audio in cloned voices | `worker` | 12 GB | en, zh | yes | no | MIT (1) |
| `fish-speech-s2` | Expressive tags and 80+ languages | `worker-fish` | 22 GB | 83 languages | yes | yes | Fish Audio Research (non-commercial) |
| `qwen3-tts` | Built-in speakers with a style instruction | `worker-qwen3` | 10 GB | en, zh, ja, ko, fr, de, es, pt, it, ru | yes | no | Apache-2.0 |
| `f5-tts` | Fast, close voice clones in English and Chinese | `worker-f5` | 3 GB | en, zh | yes | no | CC-BY-NC-4.0 |
| `chatterbox` | Close English clones with emotion control | `worker-f5` | 5 GB | en | yes | no | MIT |
| `orpheus-3b` | Emotional English speech with tags | `worker-orpheus` | 10 GB | en | no | yes | Apache-2.0 |
| `cosyvoice-2` | Cloning with a spoken style instruction | `worker-f5` | 5 GB | en, zh, ja, ko, fr, de, es, it, ru | yes | yes | Apache-2.0 |
| `parler-tts` | A voice from a text description | `worker-f5` | 3 GB | en | no | yes | Apache-2.0 |
| `dia-1b` | Two-speaker dialogue with nonverbal sounds | `worker-dia` | 10 GB | en | yes | no | Apache-2.0 |

## Optional models

Downloaded only when named: `./scripts/download-models.sh --models <id>`. They use the same workers,
so there is no extra image to build.

| Id | Good for | Worker | GPU memory | Languages | Cloning | Streaming | Licence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `chatterbox-turbo` | Fast English cloning with [laugh] style tags | `worker-f5` | 4 GB | en | yes | no | MIT |
| `chatterbox-multilingual` | Cloning in 23 languages | `worker-f5` | 6 GB | 23 languages | yes | no | MIT |
| `qwen3-tts-0.6b` | Lighter, faster Qwen3 cloning | `worker-qwen3` | 5 GB | en, zh, ja, ko, fr, de, es, pt, it, ru | yes | no | Apache-2.0 |
| `qwen3-voice-design` | Designing a new voice from a description | `worker-qwen3` | 10 GB | en, zh, ja, ko, fr, de, es, pt, it, ru | no | no | Apache-2.0 |
| `vibevoice-7b` | The best long multi-speaker audio | `worker` | 20 GB | en, zh | yes | no | MIT (1) |
| `f5-tts-fr` | Cloned French speech | `worker-f5` | 3 GB | fr | yes | no | CC-BY-NC-4.0 |
| `f5-tts-de` | Cloned German speech | `worker-f5` | 3 GB | de | yes | no | CC-BY-NC-4.0 |
| `f5-tts-es` | Cloned Spanish speech | `worker-f5` | 3 GB | es | yes | no | CC0-1.0 |
| `f5-tts-it` | Cloned Italian speech | `worker-f5` | 3 GB | it | yes | no | CC-BY-NC-4.0 |
| `f5-tts-ru` | Cloned Russian speech | `worker-f5` | 3 GB | ru | yes | no | CC-BY-NC-4.0 |
| `f5-tts-ja` | Cloned Japanese speech | `worker-f5` | 3 GB | ja | yes | no | CC-BY-NC-4.0 |
| `orpheus-3b-fr` | Emotional French speech | `worker-orpheus` | 10 GB | fr | no | yes | Apache-2.0 |
| `orpheus-3b-de` | Emotional German speech | `worker-orpheus` | 10 GB | de | no | yes | Apache-2.0 |
| `orpheus-3b-es-it` | Emotional Spanish and Italian speech | `worker-orpheus` | 10 GB | es, it | no | yes | Apache-2.0 |
| `orpheus-3b-zh` | Emotional Mandarin speech | `worker-orpheus` | 10 GB | zh | no | yes | Apache-2.0 |
| `orpheus-3b-ko` | Emotional Korean speech | `worker-orpheus` | 10 GB | ko | no | yes | Apache-2.0 |
| `orpheus-3b-hi` | Emotional Hindi speech | `worker-orpheus` | 10 GB | hi | no | yes | Apache-2.0 |

(1) The licence is MIT, and the model cards word the models as intended for research.

## Licences

Each model keeps its own licence, separate from OpenSpeakers' AGPL-3.0. Fish Audio S2-Pro and most
F5-TTS checkpoints are **non-commercial**. Read the model card before using a model's output, and
only clone voices you have permission to use.

## Which model to pick

| You want | Try |
| --- | --- |
| Quick replies with built-in voices | `kokoro` |
| Streaming with preset voices | `vibevoice` |
| A small cloning model | `f5-tts` |
| Long conversations in cloned voices | `vibevoice-1.5b` |
| Many languages and expressive tags | `fish-speech-s2` |
| A voice described in words | `parler-tts`, or `qwen3-voice-design` |
| Converting a recording to another voice | `chatterbox` or `cosyvoice-2` |
| Replacing words in a recording | `f5-tts` |

## Workers

Each worker is one container serving one Celery queue.

| Worker | Queue | Models |
| --- | --- | --- |
| `worker-kokoro` | `tts.kokoro` | Kokoro; also the similarity score |
| `worker` | `tts` | VibeVoice |
| `worker-fish` | `tts.fish-speech` | Fish Audio |
| `worker-qwen3` | `tts.qwen3` | Qwen3 TTS |
| `worker-orpheus` | `tts.orpheus` | Orpheus |
| `worker-dia` | `tts.dia` | Dia |
| `worker-f5` | `tts.f5-tts` | F5-TTS, Chatterbox, CosyVoice 2, Parler |
| `worker-asr` | `tts.asr` | faster-whisper transcription (CPU by default) |

To make a model of your own available, see [Adding a model](adding-a-model.md).
