"""VRAM limit and readings. Every function is a no-op without torch and a GPU."""

from __future__ import annotations

import gc
import logging
import time

from app.core.config import settings

logger = logging.getLogger(__name__)


def _cuda():
    try:
        import torch
    except ImportError:
        return None
    return torch.cuda if torch.cuda.is_available() else None


def memory_fraction() -> float | None:
    """GPU_MEMORY_LIMIT_GB as a share of the card, or None when unlimited."""
    cuda = _cuda()
    if cuda is None or not settings.GPU_MEMORY_LIMIT_GB:
        return None
    _free, total = cuda.mem_get_info()
    return min(1.0, settings.GPU_MEMORY_LIMIT_GB * 1e9 / total)


def apply_memory_limit() -> None:
    fraction = memory_fraction()
    if fraction is not None:
        _cuda().set_per_process_memory_fraction(fraction)


def reserved_gb() -> float | None:
    """VRAM held by this process's torch allocator (not by engine subprocesses)."""
    cuda = _cuda()
    reserved = cuda.memory_reserved() if cuda else 0
    return round(reserved / 1e9, 2) if reserved else None


def release_cache() -> None:
    gc.collect()
    cuda = _cuda()
    if cuda:
        cuda.empty_cache()


def wait_for_free_vram(required_gb: float, timeout: float = 60) -> None:
    """Give an evicted worker time to hand its VRAM back. The load itself reports a shortfall."""
    cuda = _cuda()
    if cuda is None:
        return
    deadline = time.monotonic() + timeout
    while cuda.mem_get_info()[0] < required_gb * 1e9:
        if time.monotonic() >= deadline:
            logger.warning("Still less than %.1f GB free; loading anyway", required_gb)
            return
        time.sleep(0.5)
