---
description: Loading and unloading models, the GPU lease and offline workers.
---

# Model manager and GPUs

## One model per worker

Each worker process has one `ModelManager` (`backend/app/models/manager.py`) that holds one model.
Before every load it reads the model's stored settings (GPU, enabled, keep loaded, idle timeout,
memory cap), so changes made in the UI apply without a restart.

## Loading at worker start

A standby model that is kept loaded (Kokoro) is loaded as soon as its worker is ready, so the first
request does not wait for it. The worker queues the same load task as **Load** in the UI, so the
model's stored settings apply: turn **Keep loaded** off, or disable the model, and it loads on
demand. No other model is loaded at start. If the database cannot be read then, the worker logs a
warning and the model loads on its first request.

## The GPU lease

Workers that share a card coordinate through a Redis lock per card
(`backend/app/gpu/lease.py`). The lease covers both loading and generating. It expires if its holder
dies and is extended while the holder lives.

```mermaid
flowchart TD
  task[Task for model M] --> pick[Choose the GPU]
  pick --> lease[Take the lease for that GPU]
  lease --> loaded{M already loaded there?}
  loaded -- yes --> gen[Generate]
  loaded -- no --> evict[Ask other workers to unload from that GPU]
  evict --> swap[Unload own model, load M]
  swap --> gen
  gen --> release[Release the lease; start the idle timer]
```

The holder asks the other workers to unload through a Celery remote control command. Busy models and
models set to **Keep loaded** stay. A standby model that is kept loaded (Kokoro) takes no lease and
asks nobody to unload.

## Unloading

- After the idle timeout, or the request's `keep_alive`.
- When the worker needs to load another model.
- When another worker takes the card, unless the model is kept loaded.
- After a failed generation, so that a broken model is not reused.

Some engines cannot give their GPU memory back (Orpheus and VibeVoice 7B): unloading them restarts
the worker process.

## Hung jobs

A load plus generation that runs longer than `MAX_GENERATION_SECONDS` (default 900) fails the job
and ends the worker process; Docker restarts the container.

## State and offline workers

Workers publish model state to Redis with a short expiry, so the state of a dead worker's models
disappears. Each worker also keeps a presence key per queue. A queue without one has no running
worker: its models are shown as **offline** and requests for them answer 503. A stopped worker is
noticed within 30 seconds.

## Long text and scripts

Text longer than a model's `max_chunk_chars` is split at sentence ends. Scripts use a model's
multi-speaker call where it has one and are otherwise generated turn by turn, then joined, with one
seed across all parts.
