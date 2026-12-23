---
description: Hardware and software needed to run OpenSpeakers.
---

# Requirements

## Software

- Linux.
- [Docker Engine](https://docs.docker.com/engine/install/) with the Compose v2 plugin
  (`docker compose`, not `docker-compose`).
- The NVIDIA driver and the
  [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html).
  The GPU images use PyTorch built for CUDA 12.8, so the driver must be recent enough for it.
- `git`.
- The Hugging Face CLI (`pipx install huggingface_hub`) or [`uv`](https://docs.astral.sh/uv/), to
  download models. `curl` as well if you download Dia.

## GPU memory

An 8 GB card is enough for Kokoro and F5-TTS. Larger models need more: the
[model table](../models/overview.md) lists each model's estimate. Each worker holds one model at a
time and models are swapped in and out, so the card needs room for the largest model you use plus
whatever else is loaded (see [GPUs](../configuration/gpus.md)).

Without a GPU you can start the API and the web UI, but nothing can be generated. Leave the GPU
files out of `.env`, with `COMPOSE_FILE=docker-compose.yml`; the NVIDIA driver and toolkit are then
not needed. See [Compose files](../configuration/compose-files.md#without-a-gpu).

## Disk

| What | Size |
| --- | --- |
| Smallest useful model set (`kokoro,asr,scoring`) | about 1 GB |
| All default models | about 100 GB |
| GPU worker image built from source | about 10 GB |

Each further worker image you build or pull adds to this. Model weights live in one folder,
[`MODEL_STORE_DIR`](../configuration/model-store.md), which can be on another disk.
