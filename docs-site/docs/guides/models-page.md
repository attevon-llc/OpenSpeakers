---
description: Load, unload and configure each model.
---

# The Models page

The **Models** page (`/models`) lists every model whose weights are present, grouped into
**Live: fast, streaming** (small, for quick replies) and **Quality: larger, slower**. Search and the
Cloning, Streaming and Dialogue filters narrow the list.

Each model shows its state, its memory estimate, languages and licence. A model whose worker is not running is shown as offline: its weights are
there, but nothing serves its queue. Start the worker named in the
[model table](../models/overview.md).

## Load and unload

Models load by themselves on the first request. **Load now** loads one ahead of time and **Unload**
frees its GPU memory.

## Per-model settings

Open **Settings** on a model.

| Setting | What it does |
| --- | --- |
| GPU | Which card the model uses, or automatic |
| Enabled | A disabled model cannot be used |
| Keep loaded | Never unloaded for being idle or to make room |
| Unload after idle seconds | 0 means never |
| GPU memory cap in GB | 0 means no cap |

Changes apply without a restart. A new GPU or memory cap, or disabling the model, unloads it after
its current job. Clearing a field returns it to the default.

Defaults for the idle timeout and memory cap of all models are on the **Settings** page. Their
starting values come from `MODEL_IDLE_TIMEOUT` and `GPU_MEMORY_LIMIT_GB`.

More on placement in [GPUs](../configuration/gpus.md).
