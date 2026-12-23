---
description: Generate many clips at once and download them as a ZIP.
---

# Batch

The **Batch** page (`/batch`) makes one audio file per line of text, up to 100 lines.

1. Type or paste the lines, or load a `.txt` file.
2. Pick a model and a voice. **Language and settings** holds the model's other controls.
3. Press **Generate batch**.

A progress bar counts finished jobs. Each line is its own job, so it also appears in **History**.
When at least one job is done, **Download ZIP** gives you the finished files.

<Screenshot name="batch.png" alt="The batch page: a box for one line of text per audio file, with model, language and format" caption="Batch (version 0.2; the current interface differs)" />

## From the API

`POST /api/tts/batch` queues the lines, `GET /api/tts/batches/{batch_id}` reports progress and
`GET /api/tts/batches/{batch_id}/zip` returns the files. See the
[API overview](../api-reference/overview.md).
