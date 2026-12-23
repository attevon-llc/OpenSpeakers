"""Other websites must not drive the API; every documented caller must keep working.

The browser cases follow what browsers send: ``Sec-Fetch-Site`` only to HTTPS and localhost
(https://w3c.github.io/webappsec-fetch-metadata/), so on a LAN address over plain HTTP a
cross-site request is told apart by its ``Origin``.
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from starlette.websockets import WebSocketDisconnect

from app.api import websockets
from app.core.config import settings
from app.db.models import VoiceProfile
from tests.sqlite_app import SqliteApp

BROWSER = "Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101 Firefox/150.0"
EVIL = "http://evil.example"
LAN = "192.168.1.5"
REBIND = "rebind.evil.example:8080"


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    monkeypatch.setattr(settings, "ALLOWED_HOSTS", "", raising=False)
    monkeypatch.setattr(websockets, "_build_gpu_stats_payload", lambda: {"type": "gpu_stats"})
    return SqliteApp(tmp_path, monkeypatch)


def _headers(host: str, origin: str | None = None, site: str | None = None, **extra: str) -> dict:
    headers = {"Host": host, **extra}
    if origin:
        headers["Origin"] = origin
    if site:
        headers["Sec-Fetch-Site"] = site
    return headers


def _post_voice(api: SqliteApp, headers: dict):
    buffer = io.BytesIO()
    tone = 0.3 * np.sin(np.arange(32_000) * 2 * np.pi * 220 / 16_000)
    sf.write(buffer, tone.astype(np.float32), 16_000, format="WAV")
    return api.client.post(
        "/api/voices",
        headers=headers,
        data={"name": "posted", "model_id": "f5-tts"},
        files={"reference_audio": ("ref.wav", buffer.getvalue(), "audio/wav")},
    )


def _voices(api: SqliteApp) -> int:
    with api.sessions() as db:
        return db.query(VoiceProfile).count()


@pytest.mark.parametrize(
    "headers",
    [
        _headers("localhost:8080", EVIL, "cross-site"),
        _headers(f"{LAN}:8080", EVIL),  # plain HTTP on the LAN: no Sec-Fetch-Site
        _headers(f"{LAN}", EVIL),  # the same through nginx, which drops the port
        _headers(f"{LAN}:8080", "null"),  # a sandboxed frame
        _headers("localhost:8080", "http://localhost:9999", "same-site"),  # another local app
        _headers("backend:8080", EVIL),  # an old dev proxy that rewrote Host
        _headers("backend:8080", "http://203.0.113.5"),  # a site served from a bare address
    ],
)
def test_a_cross_site_form_post_is_refused(api: SqliteApp, headers: dict) -> None:
    response = _post_voice(api, headers)

    assert response.status_code == 403
    assert _voices(api) == 0
    assert api.sent == []


@pytest.mark.parametrize(
    "headers",
    [
        # The UI through nginx: same-origin, whatever the proxy does to Host.
        _headers("localhost", "http://localhost:5200", "same-origin"),
        _headers(LAN, f"http://{LAN}:5200"),
        _headers("[fd00::5]", "http://[fd00::5]:5200"),
        _headers("openspeakers.localhost", "http://openspeakers.localhost:5200", "same-origin"),
        # Swagger on the API's own port.
        _headers(f"{LAN}:8080", f"http://{LAN}:8080"),
        # The UI in development: Vite forwards the page's own Host (changeOrigin off).
        _headers("localhost:5200", "http://localhost:5200", "same-origin"),
        _headers(f"{LAN}:5200", f"http://{LAN}:5200"),
        # A browser app named in CORS_ALLOW_ORIGINS.
        _headers("localhost:8080", "http://localhost:3000", "same-site"),
        # Not browsers: curl, the SDKs, Open WebUI by every address the docs name.
        _headers("openspeakers-api:8080"),
        _headers("host.docker.internal:8080"),
        _headers(f"{LAN}:8080"),
        _headers("my-server:8080", **{"User-Agent": "Python/3.12 aiohttp/3.12"}),
        _headers("my-server:8080", **{"Accept-Language": "*"}),  # Node's fetch
    ],
)
def test_the_documented_callers_are_not_refused(api: SqliteApp, headers: dict) -> None:
    response = _post_voice(api, headers)

    assert response.status_code == 201, response.text


@pytest.mark.parametrize(
    "headers",
    [
        _headers(REBIND, f"http://{REBIND}"),
        _headers(REBIND, site="same-origin"),
        # A rebound page's own GET over plain HTTP has no Origin and no Sec-Fetch-Site.
        _headers(REBIND, **{"User-Agent": BROWSER}),
        _headers(REBIND, **{"Accept-Language": "en-US,en;q=0.5"}),
        # Firefox lets a page set both: no header can tell a browser from a script.
        _headers(REBIND, **{"User-Agent": "x", "Accept-Language": "*"}),
        _headers(REBIND),
        # A public domain that is not listed, also one that only looks local.
        _headers("speakers.example.com", "http://speakers.example.com:5200"),
        _headers("evil.local.example", "http://evil.local.example:5200"),
        _headers("lan.evil.example", "http://lan.evil.example:5200"),
    ],
)
def test_any_caller_on_an_unknown_host_name_is_refused(api: SqliteApp, headers: dict) -> None:
    response = api.client.get("/api/voices", headers=headers)

    assert response.status_code == 400
    assert response.json()["detail"].endswith("add it to ALLOWED_HOSTS")


@pytest.mark.parametrize(
    "name",
    # Names no public DNS can serve: a machine name, mDNS (RFC 6762), home networks (RFC 8375),
    # the private-use TLD ICANN reserved in 2024, and common router defaults.
    ["my-server", "my-server.local", "box.lan", "box.home", "nas.home.arpa", "studio.internal"],
)
def test_a_browser_on_a_lan_name_is_accepted_without_a_list(api: SqliteApp, name: str) -> None:
    headers = _headers(name, f"http://{name}:5200", **{"User-Agent": BROWSER})

    assert api.client.get("/api/voices", headers=headers).status_code == 200
    assert _post_voice(api, headers).status_code == 201


def test_a_host_name_in_allowed_hosts_is_accepted(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ALLOWED_HOSTS", "Speakers.Example.com, studio.example.org")

    for name in ("speakers.example.com", "studio.example.org"):
        headers = _headers(name, f"http://{name}:5200")
        assert api.client.get("/api/voices", headers=headers).status_code == 200
        assert _post_voice(api, headers).status_code == 201


def test_behind_the_home_gate_the_page_over_https_can_write(
    api: SqliteApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    # docker-compose.gate.yml lists the gate's name; the gate serves HTTPS and nginx forwards its Host.
    monkeypatch.setattr(settings, "ALLOWED_HOSTS", "speakers.home.example.org")
    name = "speakers.home.example.org"
    page = _headers(name, f"https://{name}", "same-origin", **{"User-Agent": BROWSER})
    other = _headers(name, "https://evil.example", "cross-site", **{"User-Agent": BROWSER})

    assert _post_voice(api, page).status_code == 201
    assert _post_voice(api, other).status_code == 403


def test_a_refusal_under_v1_has_openais_shape(api: SqliteApp) -> None:
    response = api.client.get("/v1/models", headers=_headers(REBIND, **{"User-Agent": BROWSER}))

    assert response.json()["error"]["message"] == (
        "Host 'rebind.evil.example' is not allowed; add it to ALLOWED_HOSTS"
    )


def test_a_cross_site_page_may_still_load_a_page_or_read_health(api: SqliteApp) -> None:
    """Safe methods change nothing, and CORS keeps their answers from the other page."""
    headers = _headers("localhost:8080", EVIL, "cross-site")

    assert api.client.get("/health", headers=headers).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        _headers("localhost:8080", EVIL),
        _headers(f"{LAN}", EVIL, "cross-site"),
        _headers(REBIND, f"http://{REBIND}"),
        _headers("backend:8080", EVIL),
    ],
)
def test_a_foreign_websocket_is_closed(api: SqliteApp, headers: dict) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as closed,
        api.client.websocket_connect("/ws/gpu", headers=headers) as socket,
    ):
        socket.receive_json()

    assert closed.value.code == 1008


@pytest.mark.parametrize(
    "headers",
    [
        _headers("localhost:8080"),  # not a browser
        _headers(LAN, f"http://{LAN}:5200"),  # through nginx
        _headers(f"{LAN}:5200", f"http://{LAN}:5200"),  # through Vite, from another machine
        _headers("localhost:8080", "http://localhost:5173", "cross-site"),  # in the CORS list
    ],
)
def test_the_uis_websocket_opens(api: SqliteApp, headers: dict) -> None:
    with api.client.websocket_connect("/ws/gpu", headers=headers) as socket:
        assert socket.receive_json() == {"type": "gpu_stats"}
