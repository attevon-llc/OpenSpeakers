"""VRAM limit and readings. Every function is a no-op without torch and a GPU."""

from __future__ import annotations

import gc
import logging
import time

logger = logging.getLogger(__name__)


def _cuda():
    try:
        import torch
    except ImportError:
        return None
    return torch.cuda if torch.cuda.is_available() else None


_cap_gb: float | None = None  # of the model being loaded
_limited: set[int] = set()  # cards with a fraction set, which stays until set again


def memory_fraction() -> float | None:
    """The current cap as a share of the current card, or None when unlimited."""
    return share_of_card(_cap_gb) if _cap_gb else None


def share_of_card(gb: float) -> float | None:
    """``gb`` as a share of the current card, at most all of it; None without a GPU."""
    cuda = _cuda()
    if cuda is None:
        return None
    _free, total = cuda.mem_get_info()
    return min(1.0, gb * 1e9 / total)


def apply_memory_limit(cap_gb: float | None) -> None:
    global _cap_gb
    _cap_gb = cap_gb
    cuda = _cuda()
    if cuda is None:
        return
    device, fraction = cuda.current_device(), memory_fraction()
    if fraction is not None:
        cuda.set_per_process_memory_fraction(fraction, device)
        _limited.add(device)
    elif device in _limited:
        cuda.set_per_process_memory_fraction(1.0, device)
        _limited.discard(device)


def reserved_gb(device: int | None = None) -> float | None:
    """VRAM held by this process's torch allocator (not by engine subprocesses)."""
    cuda = _cuda()
    reserved = cuda.memory_reserved(device) if cuda else 0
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
