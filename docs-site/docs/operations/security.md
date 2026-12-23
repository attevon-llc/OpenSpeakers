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
| `FRONTEND_PORT` (5200) | `FRONTEND_BIND_ADDRESS`, default all interfaces | the web UI, which forwards `/api`, `/v1` and `/ws` to the backend |
| `POSTGRES_PORT` (5432) | `127.0.0.1` | PostgreSQL |
| `REDIS_PORT` (6379) | `127.0.0.1` | Redis, without a password |

`API_BIND_ADDRESS=127.0.0.1` limits the API port to this machine, but the **UI port still forwards
the API**. To keep others out, set `FRONTEND_BIND_ADDRESS=127.0.0.1` as well.

## Exposing it

Do not publish OpenSpeakers to the internet as it is. If it must be reachable beyond a trusted
network, put a reverse proxy with authentication and TLS in front and block direct access to both
ports. Ports published by Docker are not filtered by `ufw`; see
[Docker and firewalls](https://docs.docker.com/engine/network/packet-filtering-firewalls/).

## Behind a sign-in gate

`docker-compose.gate.yml` puts OpenSpeakers behind a reverse proxy that signs people in, such as
Traefik with Authelia, serving it at `https://speakers.<GATE_DOMAIN>`:

1. Start the gate first. It creates the Docker network `gate_openspeakers` and routes the name to
   `http://openspeakers-web:8080`, the web container's name on that network.
2. Set `GATE_DOMAIN` in `.env` (for `speakers.home.example.org`, `GATE_DOMAIN=home.example.org`) and
   add `docker-compose.gate.yml` to `COMPOSE_FILE`.
3. `docker compose up -d`.

With the overlay, both ports are published on `127.0.0.1` only, so the gate is the only way in from
the network, and the API accepts the gate's host name. Open WebUI and other programs keep using `/v1`
with `API_TOKEN` over their Docker network ([Open WebUI](../guides/open-webui.md)).

## Other points

- Change `POSTGRES_PASSWORD` from its default before the first start. The setup script and the
  offline installer generate a random one.
- The containers run as a non-root user with `no-new-privileges`.
- Saved voices are recordings of people. Protect `AUDIO_OUTPUT_DIR` and its backups, and only clone
  voices you have permission to use.

## Reporting a vulnerability

Do not open a public issue. Follow the
[security policy](https://github.com/attevon-llc/OpenSpeakers/blob/main/SECURITY.md).
