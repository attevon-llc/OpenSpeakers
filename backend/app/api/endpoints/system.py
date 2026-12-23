"""System health and info endpoints."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from fastapi import APIRouter

from app.core.config import settings
from app.core.registry import get_registry
from app.gpu.inventory import host_handles
from app.gpu.state import current_model, read_states
from app.schemas.system import Limits

logger = logging.getLogger(__name__)

router = APIRouter(tags=["system"])


@router.get("/health")
def health_check() -> dict:
    return {"status": "ok"}


@router.get("/api/limits", response_model=Limits)
def request_limits() -> Limits:
    return Limits(max_upload_mb=settings.MAX_UPLOAD_MB)


def gpu_stats(device_id: int) -> dict:
    """GPU readings from NVML (no torch needed); ``available: False`` when there are none."""
    try:
        import pynvml

        pynvml.nvmlInit()
        handle = host_handles(pynvml)[device_id]
        name = pynvml.nvmlDeviceGetName(handle)
        mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
        util = pynvml.nvmlDeviceGetUtilizationRates(handle)
        temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
        try:
            power_draw = pynvml.nvmlDeviceGetPowerUsage(handle) / 1000.0
            power_limit = pynvml.nvmlDeviceGetPowerManagementLimit(handle) / 1000.0
        except pynvml.NVMLError:
            power_draw = power_limit = 0.0
        try:
            fan = pynvml.nvmlDeviceGetFanSpeed(handle)
        except pynvml.NVMLError:
            fan = None
    except Exception as exc:  # no library, no driver or no such GPU
        logger.debug("No readings for GPU %s: %s", device_id, exc)
        return {"available": False}
    return {
        "available": True,
        "device_id": device_id,
        "device_name": name if isinstance(name, str) else name.decode(),
        "vram_total_gb": round(mem.total / 1e9, 1),
        "vram_used_gb": round(mem.used / 1e9, 2),
        "vram_reserved_gb": None,
        "nvidia_smi": {
            "utilization_pct": util.gpu,
            "temperature_c": temp,
            "power_draw_w": round(power_draw, 1),
            "power_limit_w": round(power_limit, 1),
            "fan_speed_pct": fan,
            "memory_used_mb": int(mem.used) // (1024 * 1024),
            "memory_total_mb": int(mem.total) // (1024 * 1024),
        },
    }


@router.get("/api/system/info")
def system_info() -> dict:
    audio_dir = Path(settings.AUDIO_OUTPUT_DIR)
    disk_usage: dict = {}
    if audio_dir.exists():
        total, used, free = shutil.disk_usage(audio_dir)
        disk_usage = {
            "total_gb": round(total / 1e9, 1),
            "used_gb": round(used / 1e9, 1),
            "free_gb": round(free / 1e9, 1),
        }

    return {
        "current_model": current_model(read_states()),
        "registered_models": list(get_registry()),
        "gpu": gpu_stats(settings.default_gpu),
        "disk": disk_usage,
        "audio_output_dir": str(audio_dir),
        "model_dir": settings.MODEL_STORE_DIR or settings.MODEL_STORE_ROOT,
    }
