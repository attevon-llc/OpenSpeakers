---
description: The application's licence and the projects behind the models.
---

# Licence and credits

## Licence

OpenSpeakers is copyright © 2026 Attevon LLC and released under the
[GNU Affero General Public License v3.0](https://github.com/attevon-llc/OpenSpeakers/blob/main/LICENSE).

**Model weights are not covered by that licence.** Each model keeps its own, shown in the
[model table](../models/overview.md); several are non-commercial. Only clone voices you have
permission to use.

## Models

| Model | By |
| --- | --- |
| [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) | hexgrad |
| [VibeVoice](https://huggingface.co/microsoft/VibeVoice-1.5B) | Microsoft; the TTS code comes from the [community fork](https://github.com/vibevoice-community/VibeVoice) |
| [Fish Audio S2-Pro](https://huggingface.co/fishaudio/s2-pro) | Fish Audio |
| [Qwen3 TTS](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) | Qwen team, Alibaba |
| [F5-TTS](https://huggingface.co/SWivid/F5-TTS) | SWivid; language checkpoints by their community authors |
| [Chatterbox](https://huggingface.co/ResembleAI/chatterbox) | Resemble AI |
| [CosyVoice 2](https://huggingface.co/FunAudioLLM/CosyVoice2-0.5B) | FunAudioLLM |
| [Orpheus](https://huggingface.co/canopylabs/orpheus-3b-0.1-ft) | Canopy Labs |
| [Parler TTS](https://huggingface.co/parler-tts/parler-tts-mini-v1) | Hugging Face |
| [Dia](https://huggingface.co/nari-labs/Dia-1.6B-0626) | Nari Labs |

## Other components

| Component | Used for |
| --- | --- |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | Transcription |
| [SpeechBrain ECAPA](https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb) | Speaker similarity |
| [Descript Audio Codec](https://github.com/descriptinc/descript-audio-codec) | Dia's audio codec |
| [SNAC](https://huggingface.co/hubertsiuzdak/snac_24khz) | Orpheus' audio codec |
| [Vocos](https://huggingface.co/charactr/vocos-mel-24khz) | F5-TTS' vocoder |
| [PostgreSQL](https://www.postgresql.org/) 18 (PostgreSQL License) | The database |
| [pgvector](https://github.com/pgvector/pgvector) (PostgreSQL License) | Stores the voiceprints |
| [VectorChord](https://github.com/pgsty/vchord) (AGPL-3.0, the same as this project) | Indexes the voiceprints for "Sounds like" |

## Related projects

- [OpenTranscribe](https://github.com/attevon-llc/OpenTranscribe): self-hosted transcription.
- [OpenProcessor](https://github.com/davidamacey/OpenProcessor): self-hosted visual AI.
