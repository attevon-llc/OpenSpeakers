# OpenSpeakers — TTS Market Research & Competitive Analysis

> Last updated: 2026-12-20 (app landscape added in section 9; Fish S2-Pro and XTTS v2 licenses corrected²). Which of these models are downloaded on the dev server, with paths and verification: `docs/MODELS.md`.
> Purpose: Track the open-source TTS model landscape, feature comparisons, and competitive positioning.

---

## 1. Complete Open-Source TTS Model Registry (2025–2026)

| Model | Org | HF Model ID | VRAM | Params | Voice Cloning | Streaming | Languages | Quality | RTF | License | Unique Capability |
| ------- | ----- | ------------- | ------ | -------- | -------------- | ----------- | ----------- | --------- | ----- | --------- | ------------------- |
| **Kokoro 82M** | Hexgrad | hexgrad/Kokoro-82M | 0.5GB | 82M | ✗ | ✓ | 8 | ⭐⭐⭐⭐⭐ | <0.5x | Apache 2.0 | Ultra-light, TTS Arena #1 |
| **VibeVoice 0.5B** | Microsoft | microsoft/VibeVoice-Realtime-0.5B | 4.5GB | 500M | ✗ | ✓ | 12 | ⭐⭐⭐⭐ | ~1x | Research | Real-time streaming |
| **VibeVoice 1.5B** | Microsoft | microsoft/VibeVoice-1.5B | 12GB | 1.5B | ✓ zero-shot | Partial | 10 | ⭐⭐⭐⭐⭐ | ~0.8x | Research | 90-min long-form, 4 speakers |
| **Fish Audio S2-Pro** | Fish Audio | fishaudio/s2-pro | 22GB | 1B+ | ✓ zero-shot | ✓ | 80+ | ⭐⭐⭐⭐⭐ | ~0.8x | Fish Audio Research License (non-commercial; commercial needs a separate license)² | 15K emotion tags |
| **Qwen3 TTS 1.7B** | Alibaba | Qwen/Qwen3-TTS | 10GB | 1.7B | ✓ zero-shot | ✓ | 10 | ⭐⭐⭐⭐⭐ | ~0.9x | Apache 2.0 | Voice design from text description |
| **F5-TTS** | SWivid | SWivid/F5-TTS | 2–4GB | ~300M | ✓ zero-shot | ✓ | EN/ZH/multi | ⭐⭐⭐⭐⭐ | **0.15x** | MIT | Flow matching, 3–5s generation |
| **Chatterbox** | Resemble AI | resemble-ai/chatterbox | 4–6GB | 600M | ✓ 5s ref | ✓ | 23 | ⭐⭐⭐⭐⭐ | ~0.8x | MIT | Emotion control, Perth watermarking |
| **Chatterbox Turbo** | Resemble AI | resemble-ai/chatterbox-turbo | 2–3GB | 350M | ✗ | ✓ | 23 | ⭐⭐⭐⭐⭐ | >1x | MIT | `[laugh]`, `[cough]` paralinguistic tags |
| **Orpheus 3B** | Canopy Labs | canopylabs/orpheus-3b-0.1-ft | 6–8GB | 3B | ✓ zero-shot | ✓ | EN | ⭐⭐⭐⭐⭐ | ~0.8x | Apache 2.0 | Emotion/intonation tags, Llama backbone |
| **Orpheus 1B** | Canopy Labs | canopylabs/orpheus-1b | 2–3GB | 1B | ✓ zero-shot | ✓ | EN | ⭐⭐⭐⭐ | ~0.9x | Apache 2.0 | Faster variant of Orpheus |
| **CosyVoice 2.0** | FunAudioLLM | FunAudioLLM/CosyVoice2-0.5B | 4–6GB | 500M | ✓ zero-shot | ✓ | Multi | ⭐⭐⭐⭐⭐ | **0.15x** | Apache 2.0 | 150ms latency, MOS 5.53 (best measured) |
| **XTTS v2** | Coqui | coqui/XTTS-v2 | 6–8GB | 467M | ✓ 6s ref | ✓ | **17** | ⭐⭐⭐⭐⭐ | ~1x | Weights: Coqui Public Model License (non-commercial); library code MPL-2.0² | Best multilingual open-source model |
| **Parler TTS Mini** | Parler/Stability | parler-tts/parler-tts-mini-v1 | 2–3GB | 500M | ✗ | ✓ | EN | ⭐⭐⭐⭐ | ~0.6x | Apache 2.0 | **Text description → voice** (no ref audio needed) |
| **Dia 1.6B** | Nari Labs | nari-labs/Dia-1.6B | 10GB | 1.6B | ✓ | ✓ | EN | ⭐⭐⭐⭐⭐ | ~0.8x | Apache 2.0 | **[S1]/[S2] dialogue generation**, nonverbal sounds |
| **Bark** | Suno | suno/bark | 10–12GB | 1.1B | Partial | Partial | Multi | ⭐⭐⭐⭐ | ~0.8x | MIT | **Music, sound effects**, laughter |
| **Higgs Audio V2** | Boson AI | bosonai/higgs-audio-v2-generation-3B | 8–12GB | 3B | ✓ zero-shot | ✓ | Multi | ⭐⭐⭐⭐⭐ | ~1x | Apache 2.0 | **Sound effects + speech**, multi-speaker |
| **StyleTTS2** | yl4579 | yl4579/StyleTTS2-LibriTTS | 4–6GB | 600M | ✓ 5–10s | ✗ | EN | ⭐⭐⭐⭐⭐ | ~0.7x | MIT | Human-level naturalness, diffusion style |
| **OpenVoice v2** | MyShell | myshell-ai/OpenVoiceV2 | 2–4GB | 200M | ✓ **1–5s** | ✗ | Multi | ⭐⭐⭐⭐⭐ | ~0.5x | MIT | **Instant cloning**, accent/emotion transfer |
| **MeloTTS** | MyShell | myshell-ai/MeloTTS-English | 1–2GB | 250M | ✗ | ✓ | EN/ZH/JA/KO/ES/FR | ⭐⭐⭐⭐ | **<0.5x** | MIT | CPU capable, 4 EN accent variants |
| **TADA** | Hume AI | HumeAI/tada-1b | 2–4GB | 1–3B | ✓ | ✓ | EN+7 | ⭐⭐⭐⭐⭐ | **0.09x** | MIT | Zero hallucinations, **11x realtime** |
| **Spark-TTS 0.5B** | SparkAudio | SparkAudio/Spark-TTS-0.5B | 2–3GB | 500M | ✓ zero-shot | ✓ | EN/ZH/multi | ⭐⭐⭐⭐⭐ | ~0.8x | MIT | BiCodec, pitch/rate/gender params |
| **MetaVoice 1B** | MetaVoice | metavoiceio/metavoice-1B-v0.1 | 4–6GB | 1.2B | ✓ 30s ref | ✓ | EN/multi | ⭐⭐⭐⭐⭐ | <1x | Apache 2.0 | Emotional speech, zero-shot |
| **ChatTTS** | 2noise | 2noise/ChatTTS | 2–4GB | 300M | ✗ | ✓ | EN/ZH | ⭐⭐⭐⭐ | ~0.5x | MIT | Dialogue prosody, interjections, pauses |
| **Mars5-TTS** | CAMB-AI | CAMB-AI/MARS5-TTS | 6–8GB | 1.2B | ✓ 5s ref | Partial | EN | ⭐⭐⭐⭐⭐ | ~0.7x | Custom | Shallow/deep clone modes |
| **VoiceCraft** | MIT/Jason | jasonppy/VoiceCraft | 6–8GB | 800M | ✓ | ✗ | EN | ⭐⭐⭐⭐ | ~0.5x | CC-BY-NC | **Speech editing** (insert/replace on existing audio) |
| **OuteTTS 0.3** | OuteAI | OuteAI/OuteTTS-0.3-1B | 2–4GB | 1B | ✓ (profiles) | ✓ | EN/JA/KO/ZH/FR/DE | ⭐⭐⭐⭐ | ~0.8x | MIT | JSON speaker profiles |
| **GPT-SoVITS** | RVC-Boss | RVC-Boss/GPT-SoVITS | 4–8GB | 500M+ | ✓ few-shot | ✗ | EN/ZH/JA/KO | ⭐⭐⭐⭐ | ~0.6x | MIT | Fine-tune adaptation, cross-lingual |
| **Piper** | Rhasspy | rhasspy/piper-voices | <2GB | 50–150M | ✗ | ✓ | 40+ | ⭐⭐⭐ | **<0.3x** | MIT | ONNX, CPU/edge, 900+ voices |
| **Matcha-TTS** | S. Mehta | shivammehta25/Matcha-TTS | 2–4GB | 200M | ✗ | ✗ | EN/multi | ⭐⭐⭐⭐ | ~0.3x | MIT | Flow matching, minimal memory |
| **LFM2.5-Audio-1.5B** | Liquid AI | LiquidAI/LFM2.5-Audio-1.5B | 5GB | 1.5B | ✗ | ✓ | EN | ⭐⭐⭐⭐⭐ | ~0.1x | LFM Open v1.0¹ | **Unified TTS+ASR+S2S**, 4 built-in voices, sub-100ms latency |

> ² Corrected 2026-12-20 from the licence files in the downloaded model folders (`fish-speech/s2-pro/LICENSE.md`, `tts-candidates/XTTS-v2/LICENSE.txt`). The earlier "MIT" and "MPL 2.0" entries were wrong for the weights. Anything shipped commercially needs its licence re-read; see the licence column in `docs/MODELS.md`.

---

## 2. VRAM Categorization

### Ultra-Light (<2GB) — Edge / CPU-capable

- Kokoro 82M (0.5GB)
- MeloTTS (1–2GB)
- Piper (0.5–2GB)
- OuteTTS 0.1-350M (<1GB)

### Light (2–8GB) — Fast, practical deployment

- Chatterbox Turbo (2–3GB) — Best quality in tier
- F5-TTS (2–4GB) — State-of-the-art speed
- Parler TTS (2–3GB) — Text description control
- Qwen3-TTS-VC-Flash (2–4GB)
- TADA (2–4GB) — Revolutionary RTF
- Spark-TTS (2–3GB)
- OpenVoice v2 (2–4GB)
- ChatTTS (2–4GB)
- Orpheus 1B (2–3GB)

- LFM2.5-Audio-1.5B (5GB) — unified TTS/ASR/S2S

### Medium (8–16GB) — Quality/speed balance

- Chatterbox (4–6GB)
- XTTS v2 (6–8GB)
- Qwen3-TTS (6–10GB) ✓
- VibeVoice 0.5B (4.5GB) ✓
- CosyVoice 2.0 (4–6GB)
- StyleTTS2 (4–6GB)
- GPT-SoVITS (4–8GB)
- MetaVoice 1B (4–6GB)
- Orpheus 3B (6–8GB)

### Heavy (16–30GB) — Best quality / multi-speaker

- VibeVoice 1.5B (12GB) ✓
- Bark (10–12GB)
- Dia 1.6B (10GB)
- Fish Audio S2-Pro (22GB) ✓ — largest

---

## 3. Unique Capability Matrix

| Capability | Models |
| ----------- | -------- |
| **Sound effects / music** | Bark, Higgs Audio V2, Fish S2-Pro (limited), MOSS-SoundEffect |
| **Text description → voice** (no reference audio) | Parler TTS, Qwen3 TTS (instruct mode), Higgs Audio V2 |
| **Two-speaker dialogue** | Dia 1.6B ([S1]/[S2]), VibeVoice 1.5B (Speaker 0/1), Higgs Audio V2 |
| **Emotional speech with fine control** | Fish S2-Pro (15K tags), Orpheus (emotion tags), ChatTTS (prosody), Chatterbox (exaggeration) |
| **Ultra-fast RTF (>10x realtime)** | TADA (0.09x), LFM2.5-Audio (~0.1x), CosyVoice 2.0 (0.15x), F5-TTS (0.15x), Kokoro (<0.5x) |
| **Unified audio model (TTS+ASR+S2S)** | LFM2.5-Audio-1.5B (Liquid AI) — single model handles all three tasks |
| **Long-form (>10 min)** | VibeVoice 1.5B (90 min), TADA (700s context) |
| **Voice conversion / transfer** | VoiceCraft (edit existing audio), OpenVoice v2 (tone transfer), VALL-E X |
| **Instant cloning (<5s reference)** | OpenVoice v2 (1s), Qwen3 TTS (3s), CosyVoice 2.0 (zero-shot) |

---

## 4. Competitor Platform Comparison

| Project | Models | Voice Cloning | Streaming | Batch | Waveform | Dark Mode | Mobile | Async Queue | Job History | Model Browser |
| --------- | -------- | -------------- | ----------- | ------- | ---------- | ----------- | -------- | ------------- | ------------- | --------------- |
| **AllTalk V2** | 6 | ✓ | ✓ | ✓ | ✗ | ✗ | ✗ | ✗ | ✓ | ✓ |
| **GPT-SoVITS** | 1 | ✓ | ✗ | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| **Kokoro-FastAPI** | 1 | ✗ | ✓ | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| **Fish Speech WebUI** | 1 | ✓ | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| **Coqui TTS Server** | 3 | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| **OpenSpeakers v1** | 5 | ✓ | ✓ | ✗ | ✗ | ✓ | ✓ | ✓ | ⚠️ | ✗ |
| **OpenSpeakers v2** | **13** | ✓ | ✓ | **✓** | **✓** | ✓ | ✓ | ✓ | **✓** | **✓** |

### AllTalk V2 Full Model List

1. F5-TTS — fastest, limited cloning
2. XTTS v2 — best quality, multilingual cloning
3. Piper — lightweight/CPU
4. Parler TTS — text description control
5. Coqui VITS — flexible
6. Custom model loading

---

## 5. Feature Gaps vs. Competitors

### Already Implemented (OpenSpeakers advantage)

- ✅ Multiple model support with hot-swap GPU management (only project with this)
- ✅ Streaming audio via WebSocket (only AllTalk has this besides us)
- ✅ Voice cloning for 3/5 models
- ✅ Full async job queue (Celery + Redis) — no other open-source TTS has this
- ✅ Real-time GPU stats via WebSocket
- ✅ Dark mode + mobile responsive (unique in the field)
- ✅ Per-model parameter UI

### Gaps to Close (this plan)

- 🔲 WaveSurfer.js waveform visualization (no competitor has this)
- 🔲 Batch generation from text file
- 🔲 Full job history with search/filter
- 🔲 Toast notifications
- 🔲 Output format selection (MP3/OGG)
- 🔲 Job cancellation
- 🔲 Voice profile rename/metadata
- 🔲 Emotion tag helper UI for Fish/Chatterbox/Orpheus
- 🔲 Model browser page with install/uninstall
- 🔲 OpenAI-compatible `/v1/audio/speech` API

### New Models to Add (Phase 5)

Priority 1: F5-TTS, Chatterbox, Orpheus 3B, CosyVoice 2.0
Priority 2: Parler TTS, Dia 1.6B, XTTS v2, MeloTTS
Priority 3: Bark, Higgs Audio V2, OpenVoice v2, TADA

---

## 6. Key Differentiators After Full Plan

1. **Only TTS UI with both streaming audio AND waveform visualization**
2. **Best-in-class job management** — async queue + WebSocket + cancel + full history
3. **Most models** — 13 vs AllTalk's 6, including unique models not in any other UI
4. **Only modern reactive frontend** — SvelteKit/Svelte 5 runes vs Gradio/vanilla JS
5. **OpenAI API drop-in** — works with Continue.dev, SillyTavern, OpenWebUI, AnythingLLM
6. **Voice metadata management** — unique: rename/tag/describe cloned voices
7. **Dialogue generation UI** — Dia 1.6B with visual [S1]/[S2] composer
8. **Text-to-voice design** — Parler TTS with natural language speaker description

---

## 7. Liquid AI — LFM2.5-Audio-1.5B Deep Dive

**Model:** `LiquidAI/LFM2.5-Audio-1.5B`
**Install:** `pip install liquid-audio`
**HuggingFace:** <https://huggingface.co/LiquidAI/LFM2.5-Audio-1.5B>
**GitHub:** <https://github.com/Liquid4All/liquid-audio>
**Blog:** <https://www.liquid.ai/blog/lfm2-audio-an-end-to-end-audio-foundation-model>

### What It Is

LFM2.5-Audio is a **unified end-to-end audio foundation model** — not a dedicated TTS model. A single 1.5B parameter model handles:

- **Text-to-Speech (TTS)**: Natural speech from text with 4 built-in voices
- **Speech Recognition (ASR)**: ~7.53% WER across 9 benchmark datasets
- **Speech-to-Speech (S2S)**: Real-time voice conversation with integrated reasoning
- **Audio Function Calling**: Voice-controlled tool use

Architecture: 1.2B language model + 115M FastConformer audio encoder. Output sample rate: 24 kHz. Context window: 32K tokens.

### Two Generation Modes

| Mode | Input | Output | Use Case |
| ------ | ------- | -------- | ---------- |
| **Sequential** | Text **or** Speech | Audio (or text for ASR) | TTS / ASR — model decides modality transitions |
| **Interleaved** | Text or Speech | Interleaved text+audio tokens | Real-time S2S conversation |

**The sequential mode is straightforward TTS**: pass text in, get audio out. The model accepts either text or speech audio as input and produces speech audio as output. This is the right mode for OpenSpeakers integration — no conversational scaffolding needed.

### Python Usage (TTS — Sequential Mode)

```python
from liquid_audio import LFM2AudioModel, LFM2AudioProcessor, ChatState

processor = LFM2AudioProcessor.from_pretrained("LiquidAI/LFM2.5-Audio-1.5B").eval()
model = LFM2AudioModel.from_pretrained("LiquidAI/LFM2.5-Audio-1.5B").eval()

chat = ChatState(processor)
chat.new_turn("system")
chat.add_text("Perform TTS. Use the US female voice.")
chat.end_turn()

chat.new_turn("user")
chat.add_text("Hello, this is a test of Liquid AI speech synthesis.")
chat.end_turn()

# Sequential mode: text in → audio tokens out
audio_tokens = model.generate_sequential(**chat, max_new_tokens=512)
# Decode audio tokens → PCM waveform
audio_pcm = processor.decode_audio(audio_tokens)
```

Input can also be an audio file (for S2S or ASR):

```python
chat.add_audio("path/to/input.wav")  # speech input instead of text
```

**4 built-in voices** (no reference audio needed — selected via system prompt):

- `US Male Voice`
- `US Female Voice`
- `UK Male Voice`
- `UK Female Voice`

### Performance

| Metric | Value |
| -------- | ------- |
| VRAM | ~5 GB |
| Parameters | 1.5B (1.2B LM + 115M audio encoder) |
| Latency | Sub-100ms end-to-end |
| Inference speed | 10x+ faster than competing S2S models |
| ASR WER | 7.53% average across 9 datasets |
| VoiceBench Score | 54.92 (outperforms 5–7B models) |
| Output sample rate | 24 kHz |

### License

**LFM Open License v1.0** (based on Apache 2.0 with revenue restriction):

- Free for individuals, researchers, nonprofits
- Free for companies with **< $10M annual revenue**
- Commercial license required (contact <sales@liquid.ai>) for larger companies
- No copyleft — proprietary fine-tunes allowed
- Attribution required

### Formats Available

- Standard HuggingFace weights (bfloat16)
- **GGUF quantized** — CPU inference via llama.cpp (`LiquidAI/LFM2.5-Audio-1.5B-GGUF`)
- **ONNX** — cross-platform deployment (`LiquidAI/LFM2.5-Audio-1.5B-ONNX`)
- MLX 4-bit quantized for Apple Silicon (`mlx-community/LFM2.5-Audio-1.5B-4bit`)

### OpenSpeakers Integration Assessment

| Factor | Assessment |
| -------- | ----------- |
| VRAM fit | ✅ 5GB — fits on main worker |
| Install | ✅ `pip install liquid-audio` |
| Voice quality | ✅ Excellent (competitive with much larger models) |
| Voice cloning | ❌ No — 4 fixed voices only |
| Languages | ❌ English only |
| Input modes | ✅ Text **or** speech → audio out (sequential mode is clean TTS) |
| API complexity | ✅ Sequential mode is straightforward — `generate_sequential()` → `decode_audio()` → WAV |
| License | ⚠️ LFM Open v1.0 — free for personal/small-company use, not Apache/MIT |
| Primary use case | ⚠️ Conversational S2S — TTS is a secondary mode (sequential inference) |

**Recommendation:** Good candidate for a future model (`lfm2-audio` model_id). With sequential mode confirmed as a direct text→audio path, the implementation is no more complex than other HuggingFace-based models. The adapter needs to:

1. Build a `ChatState` with the voice system prompt + user text
2. Call `model.generate_sequential()` → audio tokens
3. Call `processor.decode_audio()` → PCM array
4. Pack into WAV buffer via `wave` module → `GenerateResult`

The 4-voice-only limitation and English-only support are the main reasons to keep it lower priority versus adding Chatterbox or XTTS v2 first.

> ¹ LFM Open License v1.0 — see <https://www.liquid.ai/lfm-license> for full terms.

---

## 8. Industry Trends (2025–2026)

1. **Efficiency focus**: Shift to sub-5GB models maintaining quality (F5-TTS, CosyVoice 2.0)
2. **LLM-based TTS**: TADA, Spark-TTS, Orpheus, CosyVoice 2.0 use LLM backbones
3. **Emotion/prosody control**: Moving from reference-only to fine-grained text tags
4. **Multilingual native**: Most new models support 10–80+ languages from the start
5. **Streaming native**: Real-time synthesis now standard (<150ms first-chunk latency)
6. **Voice design from text**: Parler, Qwen3 enable style without reference audio
7. **Sound effects integration**: Bark, Higgs, MOSS expand beyond pure TTS

---

## 9. App Landscape Update (2026-12-20)

Section 4 compared apps from early 2026. This refresh uses GitHub API numbers read on 2026-12-20 (stars, licence, last push) and each project's own README for features and deployment. Star counts are popularity, not quality.

### 9.1 Competing apps

| Project | Stars | Licence | Last push | Shape | Engines / models | Cloning | API | Deployment | Best for |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Voicebox** (jamiepine) | 63,231 | MIT | 2026-12-16 | Local desktop "voice studio", Tauri (Rust) + Python backend | 9 engines: Qwen3-TTS (0.6B/1.7B), Qwen CustomVoice, Qwen VoiceDesign, LuxTTS, Chatterbox Multilingual, Chatterbox Turbo, TADA, Kokoro, OmniVoice (non-commercial, opt-in) | Zero-shot, multi-sample profiles, import/export | REST, OpenAI-compatible `/v1/audio/speech` and `/v1/models`, built-in MCP server | macOS (MLX), Windows (CUDA), Linux (CUDA/ROCm) installers, Docker | One person making voices: cloning, voice design, effects, stories timeline, audiobook export, dictation hotkey |
| **TTS-WebUI** (rsxdalv) | 3,334 | MIT | 2026-12-17 | Gradio + React UI, extension system | Dozens through extensions (VibeVoice, IndexTTS2, VoxCPM, XTTS, MARS5, MegaTTS3, Whisper, music and audio models) | Per extension | Per extension | winget installer and prebuilt binaries (Windows/Linux/macOS), launcher | Tinkerers who want every new model as soon as an extension exists |
| **AllTalk TTS** (erew123) | 2,479 | AGPL-3.0 | 2026-01-09 | Standalone or text-generation-webui extension | XTTS-centred, plus F5, Piper, Parler, VITS (per section 4) | XTTS cloning and fine-tuning | JSON API suite | Windows/Linux setup scripts, DeepSpeed option | LLM-chat voice for text-generation-webui; XTTS fine-tuning |
| **Speaches** (speaches-ai) | 3,824 | MIT | 2026-12-20 | Headless OpenAI-compatible server (STT + TTS + realtime), no UI | faster-whisper for STT; Kokoro and Piper for TTS | No (per README) | OpenAI API incl. Realtime, SSE streaming, dynamic model load/unload | Docker / Docker Compose, CPU or GPU | Drop-in replacement for the OpenAI audio API in agents and apps |
| **Kokoro-FastAPI** (remsky) | 5,813 | Apache-2.0 | 2026-12-01 | Dockerised API wrapper | Kokoro-82M only | Custom voicepacks via a separate tool | OpenAI-compatible speech and realtime (TTS) | Prebuilt CPU, CUDA and (experimental) ROCm images, amd64 + arm64 | Cheapest, fastest fixed-voice TTS service |
| **fish-speech** (fishaudio) | 34,241 | Fish Audio Research License | 2026-12-07 | Model repo with WebUI and API | Fish models (S2-Pro) | Zero-shot | API server | Docker / source | Best-quality single engine; commercial use needs a licence |
| **VibeVoice-ComfyUI** (Enemyx-net) | 1,595 | MIT | 2026-02-18 | ComfyUI nodes | VibeVoice 1.5B and 7B, quantised variants | Yes | None (graph nodes) | ComfyUI install | Using VibeVoice inside ComfyUI workflows |
| **openedai-speech** (matatonic) | 858 | AGPL-3.0 | 2025-02-02 | OpenAI-compatible TTS server | XTTS v2, Piper | XTTS | OpenAI-compatible | Docker | Stale (no push in about 22 months); do not build on it |
| **chatterbox-tts-api** (travisvn) | 705 | AGPL-3.0 | 2025-12-23 | OpenAI-compatible wrapper | Chatterbox | Yes | OpenAI-compatible | Docker | Chatterbox-only API |
| **OpenSpeakers** (this repo) | n/a (not public here) | see `LICENSE` | local | Web app: SvelteKit 2 / Svelte 5 + FastAPI + Celery + Redis + PostgreSQL | 11 models in `configs/models.yaml`, one worker container and queue per model group | Voice profiles, auto-transcribed references | REST, WebSocket job events, OpenAI-compatible `/v1/audio/speech`, batch of up to 100 lines | `docker compose` on a GPU host, GPU hot-swap behind one lock | A shared GPU server: queueing, batch, many models, long-form VibeVoice |

Model-level reference points: Chatterbox has 28,989 stars (MIT, last push 2026-11-04, not archived); the older registry row for it still holds.

### 9.2 What the numbers say

- **Voicebox is the market leader** for a person cloning voices. It has about 19 times the stars of the next busy app, installers for three operating systems, a native-app feel, an MCP server and OpenAI-compatible endpoints. Its README shows engines we also run (Qwen3-TTS, Chatterbox, Kokoro, TADA), so there is no model-count advantage over it for the shared ones.
- **Voicebox does not list** VibeVoice (long-form multi-speaker), Fish S2-Pro, F5-TTS, Orpheus, Dia or CosyVoice among its engines (README as read 2026-12-20). A multi-speaker long-form path and those engines are where OpenSpeakers differs today.
- **Speaches and Kokoro-FastAPI own the "OpenAI-compatible server" slot** with little code. Our `/v1/audio/speech` is a feature, not a differentiator.
- **TTS-WebUI is the breadth play** through extensions. We choose depth per model (own container and queue, VRAM-aware swapping).
- **Two projects are stale or restrictive:** openedai-speech has not been pushed since 2025-02-02, and AllTalk and the two OpenAI wrappers are AGPL (copyleft), which matters if you ever embed or fork them in a product.

### 9.3 Comparison by factor

| Factor | Voicebox | TTS-WebUI | Speaches | Kokoro-FastAPI | OpenSpeakers |
| --- | --- | --- | --- | --- | --- |
| Popularity (stars) | 63k | 3.3k | 3.8k | 5.8k | n/a |
| Primary user | One creator on a desktop | Hobbyist trying many models | Developer replacing the OpenAI audio API | Developer needing cheap TTS | Team or person with a shared GPU box |
| Install effort | Download an installer | winget or binary | `docker compose` | one `docker run` | `docker compose` + models on disk (heavy) |
| Hardware | Mac MLX, CUDA, ROCm, CPU | CUDA mostly | CPU or GPU | CPU or GPU | NVIDIA GPU server (hot-swap) |
| Job queue and batch | Serial queue, retry, stories | Per extension | Request/response | Request/response | Celery queues, batch up to 100, cancel via revoke |
| Real-time streaming | SSE status | Per extension | SSE and Realtime API | Streaming speech | WebSocket job events with `audio_chunk` |
| Voice cloning | Yes, multi-sample, plus voice design | Per extension | No | Voicepacks only | Yes, plus ASR auto-transcript for references |
| Editing and creation tools | Effects, stories timeline, takes, audiobook export | Gradio tabs | None | None | Compare, batch, history |
| Agent integration | MCP server, REST | Limited | OpenAI SDK compatible | OpenAI compatible | OpenAI-compatible endpoint |
| Frontend stack | Tauri + web UI | Gradio + React | none | simple web page | SvelteKit 2 / Svelte 5 |

### 9.4 Assessment and recommendation

There is a clear better-known project: Voicebox. It would be hard to win on desktop polish, dictation or installers, and that is not what this codebase is for. Reasons to keep building here:

1. The server model (queue, batch, per-model workers, one box with several GPUs) is a different product from a desktop app.
2. Long-form multi-speaker output (VibeVoice 7B/1.5B, MOSS-TTSD v1.0) is not in Voicebox's engine list.
3. The SvelteKit + Celery stack is already built and tested.

Features worth taking from Voicebox, in rough order of value for effort:

- **Voice design from a text description** (Qwen3-TTS VoiceDesign and VoxCPM2 are downloaded, see `docs/MODELS.md`).
- **Auto-chunking with crossfade** for long text across every engine.
- **Takes and versions** with a seed per generation.
- **Post-processing effects** through Spotify's `pedalboard` (an existing library, not hand-rolled).
- **`GET /v1/models`** next to the existing `/v1/audio/speech`.
- **MCP server** so agents can speak through the app.
- **Chaptered audiobook export.**

Not recommended: a global dictation hotkey and native installers, which only make sense for a desktop product.

### 9.5 Architecture and deployment patterns

Read from the Voicebox source (`<repos>/tts-reference/voicebox`) and the other projects' READMEs:

| Pattern | Who | Notes |
| --- | --- | --- |
| **Single-user desktop app** | Voicebox (Tauri shell + FastAPI/SQLAlchemy backend in a bundled binary, SQLite) | Listens on `127.0.0.1` by default. Its Docker docs say the API "has no built-in authentication"; to expose it on a network you put nginx or Caddy with basic auth in front. One serial generation queue |
| **Local web UI with extensions** | TTS-WebUI (Gradio + React), AllTalk | One person, one machine, installed by script or winget; each model is a plugin or extension |
| **Headless OpenAI-compatible server** | Speaches, Kokoro-FastAPI, chatterbox-tts-api, openedai-speech | One container, one or two models, no UI, no accounts; meant to be called by other software |
| **Nodes inside another tool** | VibeVoice-ComfyUI | Not an app; runs inside ComfyUI |
| **Server with queue and workers** | OpenSpeakers (FastAPI + Celery + Redis + PostgreSQL, a worker container per model group) | The only one found with a real job queue, batch, cancellation and per-model GPU isolation. Like the others it has no users or authentication yet (`rg` for auth/JWT in `backend/app` finds only the OpenAI-compat route) |

People are overwhelmingly building single-user local apps. The server-side, multi-tenant slot is nearly empty.

### 9.6 Where this app can be better than the rest

Ranked by how few competitors have it and how well it fits the existing stack:

1. **Multi-user server with accounts and API keys.** Voicebox itself says it has no auth and tells you to bolt on a reverse proxy. A shared GPU server with per-user voice libraries, per-user API keys and quotas is open ground. The queue and PostgreSQL are already here; users, keys and row-level ownership are not. Follow `rules/database.md` (integer keys inside, UUIDs outside).
2. **Long-form multi-speaker production.** VibeVoice 7B/1.5B and MOSS-TTSD v1.0 are in the dev server's model set and absent from Voicebox's engine list. Script in, labelled speakers in, chaptered audio out is a product on its own.
3. **Honest model comparison.** A "compare" page exists. Adding measured scores (speaker similarity via ECAPA, word error via the ASR workers, speed, VRAM) per model and per reference voice, stored in the database, is something no listed app publishes. The ASR workers and the evaluation code in `backend/app/eval` already exist.
4. **Voice-quality tooling for references.** Automatic reference clip cleaning, quality scoring and transcription before cloning, since clean references matter most for cloning. Partly present (auto-transcription of references).
5. **Consent and provenance built in.** Per-voice consent records, an audible or inaudible watermark option, and an audit log. Microsoft removed theirs from the community code, and Voicebox ships a `RESPONSIBLE_USE.md` but no technical enforcement was found in its README. For a shared server this is a feature and a liability shield.
6. **Throughput features a desktop app cannot offer.** Batch of many lines with priorities, multiple GPUs per queue, retries, webhooks on completion, and scheduled jobs.
7. **Catch up on creator features cheaply** with existing libraries (voice design from the Qwen3 and MOSS models, `pedalboard` effects, chunking with crossfade) so single-user polish is not the reason to pick something else.

What not to chase: native installers, dictation hotkeys, and a desktop shell. A web app on a GPU box is the differentiator.

### 9.7 Supply-chain note

Kokoro-FastAPI's README records a November 2026 takeover of the `hexgrad/Kokoro-82M` HuggingFace account, where a fine-tuned copy of the weights with changed outputs was published (the maintainers say their images pin a commit and a SHA-256, so they were not affected). The local Kokoro snapshot here was downloaded in March 2026, before that. For every new download, record the revision and hash, and do not treat "matches HuggingFace today" as proof the weights are clean. `docs/MODELS.md` has the verification details.

### 9.8 How VibeVoice is rated outside this project (2026-12-20)

Evidence quality is marked: **paper** (authors' own report), **third-party paper**, **blog** (secondary, often unsourced), **issue** (GitHub issue tracker). No Reddit or forum threads were returned by the search tool, so there is no community-sentiment data here beyond GitHub issues and review blogs.

| Claim | Source | Evidence |
| --- | --- | --- |
| 1.5B on Seed-TTS-eval: English WER 3.04%, speaker similarity 0.689; Chinese CER 1.16%, similarity 0.744. Reference system Seed-TTS scores 2.25% and 0.762 on English, so VibeVoice trails it on short-form cloning | [VibeVoice Technical Report](https://arxiv.org/pdf/2508.19205) | Paper (authors' own). Similarity uses WavLM-large |
| On Microsoft's long-form podcast evaluation the 7B is reported ahead of Gemini 2.5 Pro and ElevenLabs v3 alpha on subjective scores (MOS 3.71 vs 3.55 vs 3.34), with WER 1.29% and similarity 0.692 | [1kpapers summary](https://www.1kpapers.com/papers/vibevoice-technical-report), [Applied AI Tools](https://appliedai.tools/ai-for-content/microsoft-vibevoice-tts-open-source-explained-with-user-review-analysis/) | Blog summaries of the paper; MOS figures not confirmed against the original |
| On the MOSS-TTSD dialogue evaluation, VibeVoice-7B English similarity 0.714 and WER 9.46%, level with Gemini 2.5 Pro (0.679, 8.59%) and Flash (0.719, 8.71%) | [OpenMOSS/MOSS-TTS](https://github.com/OpenMOSS/MOSS-TTS) | Competitor's own table (MOSS-TTSD is the model compared against), different dataset and metric |
| Voxtral TTS paper compares ElevenLabs v3 and Flash v2.5 on Seed-TTS, but not VibeVoice; speaker similarity there uses ECAPA-TDNN | [Voxtral TTS paper](https://arxiv.org/pdf/2603.25551) | Third-party paper. Numbers are not comparable with the WavLM-based ones above |
| Chatterbox 5/5 and F5-TTS 4.5/5 for clone quality on a community chart; Chatterbox called the strongest zero-shot cloner of the small models; Qwen3-TTS leads on clone speed (3 s reference) and Apache-2.0 | [TTS-Model-Comparison-Chart](https://github.com/mirfahimanwar/TTS-Model-Comparison-Chart/), [LocalAIMaster](https://localaimaster.com/blog/local-ai-voice-clone) | Community chart and blog; subjective |
| VibeVoice described as "the only open-weights game in town" for a 90-minute, 4-speaker podcast; cloning supported but not its main selling point | [LocalAIMaster VibeVoice guide](https://localaimaster.com/blog/vibevoice-local-setup-guide) | Blog |
| Spontaneous background music or sounds that Microsoft says it cannot directly control; more likely when the voice prompt contains music or the text opens with phrases like "Welcome to" or "Hello" | [Microsoft FAQ](https://github.com/microsoft/VibeVoice/blob/main/docs/vibevoice-tts.md), [issue #63](https://github.com/microsoft/VibeVoice/issues/63) | Official docs plus an issue report on the 7B even with tuned settings |
| No overlapping speech or cross-talk; English and Chinese only (other languages may give unexpected audio); not recommended for commercial or real-world use without further testing | [Technical report](https://arxiv.org/pdf/2508.19205), Microsoft FAQ | Paper and official docs |
| Large (7B) variant described by some users as unstable in multi-speaker scenarios | [Applied AI Tools](https://appliedai.tools/ai-for-content/microsoft-vibevoice-tts-open-source-explained-with-user-review-analysis/) | Blog aggregating reviews; dates unclear, weakest evidence in this table |

**Reading across the sources.** VibeVoice's strength is long, multi-speaker, conversational audio, where its own paper and a competitor's table both put it level with or ahead of Gemini 2.5 and ElevenLabs. For short single-voice cloning the evidence points to Chatterbox, F5-TTS and Seed-TTS-class models as at least as good. The 1.5B trails Seed-TTS on the authors' own table. Documented weaknesses are random background music, English and Chinese only, no overlapping speech, and a research-only statement. No report found of speaker drift or hallucination specific to VibeVoice. Not found: Reddit and forum threads, TTS Arena rankings for VibeVoice, and any single benchmark running VibeVoice, ElevenLabs, Chatterbox and Qwen3-TTS through the same pipeline. Papers use different similarity encoders, so their numbers cannot be compared directly.

---

## 10. Sources

- [F5-TTS GitHub](https://github.com/SWivid/F5-TTS)
- [XTTS v2 HuggingFace](https://huggingface.co/coqui/XTTS-v2)
- [Chatterbox — Resemble AI](https://www.resemble.ai/chatterbox/)
- [Fish Audio S2-Pro](https://fish.audio/s2/)
- [Qwen3-TTS GitHub](https://github.com/QwenLM/Qwen3-TTS)
- [VibeVoice — Microsoft](https://microsoft.github.io/VibeVoice/)
- [CosyVoice 2.0](https://cosyvoice.org/)
- [Kokoro TTS](https://huggingface.co/hexgrad/Kokoro-82M)
- [Bark — Suno](https://github.com/suno-ai/bark)
- [StyleTTS2](https://github.com/yl4579/StyleTTS2)
- [MeloTTS — MyShell](https://github.com/myshell-ai/MeloTTS)
- [OpenVoice v2](https://github.com/myshell-ai/OpenVoice)
- [VoiceCraft](https://github.com/jasonppy/VoiceCraft)
- [Orpheus TTS — Canopy Labs](https://github.com/canopyai/Orpheus-TTS)
- [AllTalk TTS](https://github.com/erew123/alltalk_tts)
- [GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS)
- [Kokoro-FastAPI](https://github.com/remsky/Kokoro-FastAPI)
- [WaveSurfer.js](https://wavesurfer.xyz/)
- [TADA — Hume AI](https://www.hume.ai/blog/opensource-tada)
- [Spark-TTS](https://github.com/SparkAudio/Spark-TTS)
- [Dia — Nari Labs](https://github.com/nari-labs/dia)
- [Higgs Audio V2 — Boson AI](https://github.com/boson-ai/higgs-audio)
- [Liquid AI LFM2.5-Audio-1.5B](https://huggingface.co/LiquidAI/LFM2.5-Audio-1.5B)
- [Liquid AI LFM2-Audio Blog Post](https://www.liquid.ai/blog/lfm2-audio-an-end-to-end-audio-foundation-model)
- [liquid-audio GitHub](https://github.com/Liquid4All/liquid-audio)
- [LFM Open License v1.0](https://www.liquid.ai/lfm-license)
- [BentoML TTS overview](https://www.bentoml.com/blog/exploring-the-world-of-open-source-text-to-speech-models)
- [Modal TTS overview](https://modal.com/blog/open-source-tts)
- [Voicebox (jamiepine)](https://github.com/jamiepine/voicebox) — README and GitHub API, read 2026-12-20
- [TTS-WebUI (rsxdalv)](https://github.com/rsxdalv/TTS-WebUI)
- [Speaches](https://github.com/speaches-ai/speaches)
- [openedai-speech](https://github.com/matatonic/openedai-speech)
- [chatterbox-tts-api](https://github.com/travisvn/chatterbox-tts-api)
- [VibeVoice-ComfyUI](https://github.com/Enemyx-net/VibeVoice-ComfyUI)
- [vibevoice-community/VibeVoice](https://github.com/vibevoice-community/VibeVoice)
- [Microsoft VibeVoice README (removal notice 2025-09-05)](https://github.com/microsoft/VibeVoice)
- [VibeVoice-1.5B model card (safeguards)](https://huggingface.co/microsoft/VibeVoice-1.5B)
- [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2), [IndexTTS-2](https://huggingface.co/IndexTeam/IndexTTS-2), [Voxtral TTS](https://huggingface.co/mistralai/Voxtral-4B-TTS-2603)
- [Cekura open-source TTS roundup](https://www.cekura.ai/blogs/open-source-tts), [Thunder Compute roundup](https://www.thundercompute.com/blog/best-open-source-text-to-speech-models)
