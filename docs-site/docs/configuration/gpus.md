---
description: Choose which cards OpenSpeakers uses and where each model goes.
---

# GPUs

GPU numbers are the ones `nvidia-smi` shows.

## One card

`GPU_DEVICE_ID` (default `0`) is the card everything uses.

## Several cards

1. Set `ALLOWED_GPUS` to every card the stack may use, for example `0,2`. Containers see only these,
   and the UI chooses only among them.
2. Append `docker-compose.multigpu.yml` to `COMPOSE_FILE`, after `docker-compose.gpu.yml`. Without
   it the containers do not start with more than one card.
3. Run `docker compose up -d`.

```bash
ALLOWED_GPUS=0,2
COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml:docker-compose.multigpu.yml
```

## Where a model goes

A model is placed by the first of these that applies:

1. the GPU set for it in its [settings](../guides/models-page.md);
2. the card it is already on;
3. its worker's `GPU_DEVICE_ID_<GROUP>`;
4. otherwise, the card with the most free memory among those large enough.

The group names come from the worker's queue:

| Worker | Variable |
| --- | --- |
| `worker` | `GPU_DEVICE_ID_MAIN` |
| `worker-kokoro` | `GPU_DEVICE_ID_KOKORO` |
| `worker-fish` | `GPU_DEVICE_ID_FISH` |
| `worker-qwen3` | `GPU_DEVICE_ID_QWEN3` |
| `worker-f5` | `GPU_DEVICE_ID_F5` |
| `worker-orpheus` | `GPU_DEVICE_ID_ORPHEUS` |
| `worker-dia` | `GPU_DEVICE_ID_DIA` |

## Sharing a card

Each worker holds one model at a time. A lease per card lets only one worker at a time load and
generate on it, and before loading, the holder asks the other workers to unload their models from
that card. A model set to **Keep loaded** is not unloaded by such a request.

Kokoro is the exception: it is a standby model, kept loaded by default, and does not wait for the
lease. Allow for its memory (about 0.5 GB) on its card.

Other programs using the same card are not managed. Leave them enough memory, or give OpenSpeakers
another card.

## Idle models

Idle models unload after `MODEL_IDLE_TIMEOUT` seconds (default 300). A request's `keep_alive`
overrides that: `-1` keeps the model from unloading for being idle, `0` unloads it after the
request. It can still be unloaded to make room for another worker unless **Keep loaded** is set.
