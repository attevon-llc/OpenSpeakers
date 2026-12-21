"""Model settings kept in the database: resolution, the allowed-GPU boundary, fit and the API."""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.core.registry import get_registry
from app.gpu import inventory
from app.gpu.inventory import GpuInfo, visible_gpus
from app.models import manager as manager_module
from app.services import model_settings as service
from app.services.model_settings import Override, choose_gpu, fit_error, resolve
from app.tasks import residency_tasks
from tests.fakes import FakeRedis
from tests.sqlite_app import SqliteApp
from tests.test_residency import Rig

GB = 10**9


def card(index: int, total: float = 48, free: float = 40) -> GpuInfo:
    return GpuInfo(index, f"uuid-{index}", "Test card", int(total * GB), int(free * GB))


def allow(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(settings, "ALLOWED_GPUS", value)


# -- The boundary and resolution ----------------------------------------------


def test_allowed_gpus_default_to_the_one_configured_card(monkeypatch: pytest.MonkeyPatch) -> None:
    allow(monkeypatch, "")
    monkeypatch.setattr(settings, "GPU_DEVICE_ID", 2)
    assert settings.allowed_gpu_list == [2]
    allow(monkeypatch, "2, 0")
    assert settings.allowed_gpu_list == [0, 2]


def test_env_and_registry_seed_the_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "GPU_MEMORY_LIMIT_GB", 24.0)
    kokoro = resolve(get_registry()["kokoro"], {})
    f5 = resolve(get_registry()["f5-tts"], {})
    assert (kokoro.enabled, kokoro.keep_loaded, f5.keep_loaded) == (True, True, False)
    assert (f5.gpu, f5.idle_unload_seconds, f5.memory_cap_gb) == (None, None, 24.0)


def test_a_model_setting_wins_over_the_global_default() -> None:
    rows = {
        service.DEFAULTS_ID: Override(idle_unload_seconds=60, memory_cap_gb=20.0),
        "f5-tts": Override(idle_unload_seconds=5),
    }
    f5 = resolve(get_registry()["f5-tts"], rows)
    dia = resolve(get_registry()["dia-1b"], rows)
    assert (f5.idle_unload_seconds, f5.memory_cap_gb) == (5, 20.0)
    assert dia.idle_unload_seconds == 60


def test_a_cap_of_zero_lifts_the_global_cap() -> None:
    rows = {
        service.DEFAULTS_ID: Override(memory_cap_gb=20.0),
        "f5-tts": Override(memory_cap_gb=0),
    }
    assert resolve(get_registry()["f5-tts"], rows).memory_cap_gb is None


@pytest.mark.parametrize("wanted", [None, 1, 7])
def test_a_card_outside_the_allowed_ones_is_never_chosen(
    wanted: int | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow(monkeypatch, "0,2")
    monkeypatch.setenv("GPU_DEVICE_ID_F5", "1")
    spec = get_registry()["f5-tts"]
    chosen = choose_gpu(spec, wanted, [card(0), card(1, free=47), card(2)])
    assert chosen in (0, 2)


def test_a_chosen_card_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    allow(monkeypatch, "0,2")
    assert choose_gpu(get_registry()["f5-tts"], 2, [card(0), card(2)]) == 2


def test_automatic_takes_the_freest_card_and_stays_on_a_loaded_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow(monkeypatch, "0,2")
    spec = get_registry()["f5-tts"]
    cards = [card(0, free=5), card(2, free=30)]
    assert choose_gpu(spec, None, cards) == 2
    assert choose_gpu(spec, None, cards, current=0) == 0


def test_a_model_fits_only_within_card_and_cap() -> None:
    spec = get_registry()["dia-1b"]  # 10 GB
    assert fit_error(spec, None, card(0)) is None
    assert "8 GB" in fit_error(spec, None, card(0, total=8))
    assert "cap" in fit_error(spec, 6.0, card(0))
    assert "free" in fit_error(spec, None, card(0, free=4), reclaimable_gb=0)
    assert fit_error(spec, None, card(0, free=4), reclaimable_gb=10) is None


# -- Host indexes inside a container ------------------------------------------


def nvml(*minors: int) -> SimpleNamespace:
    """NVML as a container sees it: only the given cards, numbered from 0."""
    return SimpleNamespace(
        NVMLError=RuntimeError,
        nvmlInit=lambda: None,
        nvmlDeviceGetCount=lambda: len(minors),
        nvmlDeviceGetHandleByIndex=lambda i: minors[i],
        nvmlDeviceGetMinorNumber=lambda h: h,
        nvmlDeviceGetUUID=lambda card_no: f"GPU-{card_no}",
        nvmlDeviceGetName=lambda _h: b"Card",
        nvmlDeviceGetMemoryInfo=lambda _h: SimpleNamespace(total=48 * GB, free=GB),
    )


def test_container_indexes_map_back_to_host_indexes(monkeypatch: pytest.MonkeyPatch) -> None:
    allow(monkeypatch, "0,2")
    found = visible_gpus(nvml(0, 2))
    assert [(g.index, g.uuid) for g in found] == [(0, "GPU-0"), (2, "GPU-2")]


def test_cards_that_are_not_allowed_are_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    allow(monkeypatch, "2")
    assert [g.uuid for g in visible_gpus(nvml(0, 1, 2))] == ["GPU-2"]


def test_minor_numbers_that_differ_from_host_indexes_go_by_bus_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow(monkeypatch, "0,2")
    assert [(g.index, g.uuid) for g in visible_gpus(nvml(4, 5))] == [
        (0, "GPU-4"),
        (2, "GPU-5"),
    ]


def container(*cards: tuple[str, int]) -> SimpleNamespace:
    """NVML in a container: its cards in PCI bus order, each as (uuid, minor number)."""
    fake = nvml(*range(len(cards)))
    fake.nvmlDeviceGetMinorNumber = lambda h: cards[h][1]
    fake.nvmlDeviceGetUUID = lambda h: cards[h][0]
    return fake


# A host where minor numbers do not follow the PCI bus order that nvidia-smi indexes by.
SWAPPED_HOST = (("GPU-a", 0), ("GPU-b", 2), ("GPU-c", 1))


@pytest.mark.parametrize("listed", ["1,2", "2,1"])
def test_list_order_and_minor_numbers_never_move_a_card(
    monkeypatch: pytest.MonkeyPatch, listed: str
) -> None:
    allow(monkeypatch, listed)
    found = visible_gpus(container(*SWAPPED_HOST[1:]))
    assert [(g.index, g.uuid) for g in found] == [(1, "GPU-b"), (2, "GPU-c")]


def test_every_card_keeps_its_nvidia_smi_index(monkeypatch: pytest.MonkeyPatch) -> None:
    allow(monkeypatch, "2,0,1")
    found = visible_gpus(container(*SWAPPED_HOST))
    assert [(g.index, g.uuid) for g in found] == [(0, "GPU-a"), (1, "GPU-b"), (2, "GPU-c")]


def test_a_missing_card_is_never_guessed(monkeypatch: pytest.MonkeyPatch) -> None:
    allow(monkeypatch, "1,2")
    assert visible_gpus(container(("GPU-c", 1))) == []


# -- The worker ----------------------------------------------------------------


class Settled(Rig):
    """A worker reading ``rows``, on two allowed cards, that records which card it binds."""

    def __init__(self, rows: dict, monkeypatch: pytest.MonkeyPatch, cards=None) -> None:
        self.bound: list[int] = []
        allow(monkeypatch, "0,2")
        monkeypatch.setattr(manager_module, "read_overrides", lambda: dict(rows))
        monkeypatch.setattr(inventory, "visible_gpus", lambda: cards or [card(0), card(2)])
        monkeypatch.setattr(inventory, "bind", lambda gpu, _spec: self.bound.append(gpu.index))
        super().__init__([], FakeRedis(), threading.Lock())

    def published(self, model_id: str) -> dict:
        return self.manager._store.read([model_id])[model_id]


def test_a_new_card_unloads_the_model_first(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = {"f5-tts": Override(gpu=0)}
    rig = Settled(rows, monkeypatch)
    rig.run("f5-tts")
    rig.events.clear()
    rows["f5-tts"] = Override(gpu=2)
    rig.run("f5-tts")
    assert rig.events == ["evict-others me", "unload f5-tts", "load f5-tts"]
    assert rig.bound[-1] == 2
    assert rig.published("f5-tts")["gpu"] == 2


def test_a_disabled_model_is_not_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    rig = Settled({"f5-tts": Override(enabled=False)}, monkeypatch)
    with pytest.raises(service.ModelDisabledError):
        rig.run("f5-tts")
    assert rig.events == []


def test_a_model_that_cannot_fit_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    rig = Settled({}, monkeypatch, cards=[card(0, total=8), card(2, total=8)])
    with pytest.raises(service.DoesNotFitError):
        rig.run("dia-1b")
    assert rig.events == []


def test_changes_apply_to_a_loaded_model_without_a_restart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows: dict = {}
    rig = Settled(rows, monkeypatch)
    rig.run("f5-tts")
    rows["f5-tts"] = Override(idle_unload_seconds=5)
    rig.manager.refresh_settings()
    rig.now += 6
    rig.manager.unload_idle()
    assert rig.state("f5-tts") == "idle"

    rig.run("f5-tts")
    rows["f5-tts"] = Override(enabled=False)
    rig.manager.refresh_settings()
    assert rig.state("f5-tts") == "idle"


def test_keep_loaded_survives_idleness_and_eviction(monkeypatch: pytest.MonkeyPatch) -> None:
    rig = Settled({"f5-tts": Override(keep_loaded=True)}, monkeypatch)
    rig.run("f5-tts")
    rig.now += 10_000
    rig.manager.unload_idle()
    assert rig.manager.evict() is None
    assert rig.state("f5-tts") == "loaded"


def test_a_standby_model_no_longer_kept_loaded_takes_the_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rig = Settled({"kokoro": Override(keep_loaded=False)}, monkeypatch)
    rig.run("kokoro")
    assert rig.lock_log == ["acquire", "release"]


# -- The API --------------------------------------------------------------------


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SqliteApp:
    allow(monkeypatch, "0,2")
    monkeypatch.setattr(settings, "API_TOKEN", "")
    monkeypatch.setattr(inventory, "visible_gpus", lambda: [card(0), card(2, total=8, free=6)])
    app = SqliteApp(tmp_path, monkeypatch)
    app.unloads = []
    monkeypatch.setattr(
        residency_tasks.unload_model,
        "apply_async",
        lambda args, queue: app.unloads.append((args[0], queue)),
    )
    return app


def test_gpus_lists_only_allowed_cards(api: SqliteApp) -> None:
    assert api.client.get("/api/gpus").json() == [
        {"index": 0, "name": "Test card", "vram_total_gb": 48.0, "vram_free_gb": 40.0},
        {"index": 2, "name": "Test card", "vram_total_gb": 8.0, "vram_free_gb": 6.0},
    ]


def test_settings_are_saved_and_unload_the_model(api: SqliteApp) -> None:
    body = api.client.patch(
        "/api/models/f5-tts/settings", json={"gpu": 2, "idle_unload_seconds": 30}
    ).json()
    assert (body["gpu"], body["idle_unload_seconds"]) == (2, 30)
    assert api.unloads == [("f5-tts", "tts.f5-tts")]
    api.restart()
    assert api.client.get("/api/models/f5-tts/settings").json()["gpu"] == 2


def test_null_returns_a_setting_to_the_default(api: SqliteApp) -> None:
    api.client.patch("/api/models/f5-tts/settings", json={"gpu": 2, "enabled": False})
    body = api.client.patch("/api/models/f5-tts/settings", json={"gpu": None}).json()
    assert (body["gpu"], body["enabled"]) == (None, False)


def test_a_card_that_is_not_allowed_is_refused(api: SqliteApp) -> None:
    answer = api.client.patch("/api/models/f5-tts/settings", json={"gpu": 1})
    assert answer.status_code == 422
    assert api.client.get("/api/models/f5-tts/settings").json()["gpu"] is None


def test_a_card_that_cannot_hold_the_model_is_refused(api: SqliteApp) -> None:
    answer = api.client.patch("/api/models/dia-1b/settings", json={"gpu": 2})
    assert answer.status_code == 409
    assert "8 GB" in answer.json()["detail"]
    fits = api.client.get("/api/models/dia-1b/settings").json()["gpus"]
    assert [(g["index"], g["problem"] is None) for g in fits] == [(0, True), (2, False)]


@pytest.mark.parametrize(
    "body", [{"idle_unload_seconds": -1}, {"memory_cap_gb": -2}, {"colour": "red"}]
)
def test_bad_values_are_refused(api: SqliteApp, body: dict) -> None:
    assert api.client.patch("/api/models/f5-tts/settings", json=body).status_code == 422


def test_unknown_model_settings_are_404(api: SqliteApp) -> None:
    assert api.client.get("/api/models/nope/settings").status_code == 404


def test_global_defaults_are_saved_and_reported(api: SqliteApp) -> None:
    answer = api.client.patch("/api/settings/defaults", json={"idle_unload_seconds": 120})
    assert answer.json()["idle_unload_seconds"] == 120
    assert api.client.get("/api/models/status").json()["idle_unload_seconds"] == 120
    model = api.client.get("/api/models/f5-tts/settings").json()
    assert model["effective"]["idle_unload_seconds"] == 120


def test_a_disabled_model_takes_no_jobs_and_is_not_offered(api: SqliteApp) -> None:
    api.client.patch("/api/models/kokoro/settings", json={"enabled": False})
    models = {m["id"]: m for m in api.client.get("/api/models").json()}
    assert (models["kokoro"]["enabled"], models["f5-tts"]["enabled"]) == (False, True)
    job = api.client.post("/api/tts/generate", json={"model_id": "kokoro", "text": "Hi"})
    assert job.status_code == 409
    assert api.client.post("/api/models/kokoro/load").status_code == 409
    assert "kokoro" not in {m["id"] for m in api.client.get("/v1/models").json()["data"]}
    feed = {m["id"]: m for m in api.client.get("/v1/status").json()["models"]}
    assert (feed["kokoro"]["available"], feed["kokoro"]["reason"]) == (False, "disabled")
    assert api.sent == []


def test_the_status_feed_names_the_chosen_card(api: SqliteApp) -> None:
    api.client.patch("/api/models/f5-tts/settings", json={"gpu": 2})
    feed = {m["id"]: m for m in api.client.get("/v1/status").json()["models"]}
    assert feed["f5-tts"]["gpu"] == 2


def test_a_worker_that_cannot_tell_its_cards_apart_refuses_to_guess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cuda = SimpleNamespace(is_available=lambda: True, device_count=lambda: 2)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=cuda))
    with pytest.raises(RuntimeError, match="NVML"):
        inventory.bind(None, get_registry()["f5-tts"])
