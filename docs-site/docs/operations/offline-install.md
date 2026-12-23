---
description: Package a built install for a machine without internet access.
---

# Offline installation

Build a package on a machine with internet access and copy it to the target.

## On the connected machine

In a source checkout, with `docker-compose.prod.yml` **not** in `COMPOSE_FILE`:

```bash
./scripts/download-models.sh          # or --models with the ids you need
docker compose build                  # every image
./scripts/package-offline.sh          # writes dist/openspeakers-offline-<date>/
```

The script needs `rsync`. Options: `-o <dir>` sets the output folder, `--no-models` leaves the
weights out, `--dry-run` prints what it would do.

The package holds the images, the compose files, `.env.example`, `configs/`, the VibeVoice code,
an `install.sh` and, from the model store, what the model registry (`configs/models.yaml`) names:

- `open_speakers/` (the Hugging Face cache, so most models)
- the folder of each registered model that keeps its own, for example `fish-speech/s2-pro/`,
  `vibevoice/VibeVoice-1.5B/` or `tts-candidates/chatterbox-turbo/`, when it has been downloaded

Other folders in the store are left out, and the script names each of them.

## On the target

Docker with the Compose plugin and, for the GPU workers, the NVIDIA Container Toolkit must already be
installed.

```bash
cd openspeakers-offline-<date>
./install.sh
```

`install.sh` loads the images, creates `.env` with the offline compose files and a random database
password, adds a random `API_TOKEN` when `.env` has none (`/v1` clients such as Open WebUI need it
as their API key), and starts the stack. Review `.env` afterwards: `MODEL_STORE_DIR`, `GPU_DEVICE_ID`,
`API_BIND_ADDRESS`.
