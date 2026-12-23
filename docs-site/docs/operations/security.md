---
description: What is protected, what is not, and how to expose OpenSpeakers safely.
---

# Security

OpenSpeakers is built for a trusted network. It has no user accounts.

## What is not protected

- The web UI and every `/api` route have **no authentication**. Anyone who can reach them can
  generate speech, read and delete jobs, and use and delete saved voices.
- `API_TOKEN` protects only `/v1`. The setup script and the offline installer generate one; in a build
  from source it is empty, and `/v1` open, until you set it.

## Ports

| Port | Published on | Contains |
| --- | --- | --- |
| `BACKEND_PORT` (8080) | `API_BIND_ADDRESS`, default `0.0.0.0` | `/api`, `/v1`, `/ws`, Swagger |
| `FRONTEND_PORT` (5200) | all interfaces | the web UI, which forwards `/api`, `/v1` and `/ws` to the backend |
| `POSTGRES_PORT` (5432) | `127.0.0.1` | PostgreSQL |
| `REDIS_PORT` (6379) | `127.0.0.1` | Redis, without a password |

`API_BIND_ADDRESS=127.0.0.1` limits the API port to this machine, but the **UI port still forwards
the API on all interfaces**. To keep others out, block the UI port as well.

## Exposing it

Do not publish OpenSpeakers to the internet as it is. If it must be reachable beyond a trusted
network, put a reverse proxy with authentication and TLS in front and block direct access to both
ports. Ports published by Docker are not filtered by `ufw`; see
[Docker and firewalls](https://docs.docker.com/engine/network/packet-filtering-firewalls/).

## Other points

- Change `POSTGRES_PASSWORD` from its default before the first start. The setup script and the
  offline installer generate a random one.
- The containers run as a non-root user with `no-new-privileges`.
- Saved voices are recordings of people. Protect `AUDIO_OUTPUT_DIR` and its backups, and only clone
  voices you have permission to use.

## Reporting a vulnerability

Do not open a public issue. Follow the
[security policy](https://github.com/attevon-llc/OpenSpeakers/blob/main/SECURITY.md).
