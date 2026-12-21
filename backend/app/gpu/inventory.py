"""The allowed cards as this container sees them, under their host indexes.

A container numbers only its own cards, from 0. The host index is the NVML minor number
(/dev/nvidiaN); where the two differ, both sides still count in PCI bus order.
https://docs.nvidia.com/deploy/nvml-api/group__nvmlDeviceQueries.html
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from app.core.config import settings
from app.core.registry import ModelSpec

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GpuInfo:
    index: int  # on the host
    uuid: str
    name: str
    total_bytes: int
    free_bytes: int


def _text(value: str | bytes) -> str:
    return value if isinstance(value, str) else value.decode()


def visible_gpus(pynvml=None) -> list[GpuInfo]:
    """The allowed cards NVML shows here; empty without a driver. Never one that is not allowed."""
    allowed = settings.allowed_gpu_list
    if pynvml is None:
        try:
            import pynvml
        except ImportError:
            return []
    try:
        pynvml.nvmlInit()
        handles = [pynvml.nvmlDeviceGetHandleByIndex(i) for i in range(pynvml.nvmlDeviceGetCount())]
        try:
            minors = [pynvml.nvmlDeviceGetMinorNumber(h) for h in handles]
        except (AttributeError, pynvml.NVMLError):
            minors = []
        if len(handles) == len(allowed) and not set(allowed) <= set(minors):
            found = list(zip(allowed, handles, strict=True))
        else:
            found = [(m, h) for m, h in zip(minors, handles, strict=True) if m in allowed]
        cards = []
        for index, handle in found:
            memory = pynvml.nvmlDeviceGetMemoryInfo(handle)
            cards.append(
                GpuInfo(
                    index,
                    _text(pynvml.nvmlDeviceGetUUID(handle)),
                    _text(pynvml.nvmlDeviceGetName(handle)),
                    memory.total,
                    memory.free,
                )
            )
        return cards
    except (pynvml.NVMLError, OSError) as exc:  # no driver or a card that fell off the bus
        logger.debug("Cannot read the GPUs: %s", exc)
        return []


def bind(gpu: GpuInfo | None, spec: ModelSpec) -> int | None:
    """Make ``gpu`` this thread's "cuda"; returns its torch index, None without torch or a GPU.

    Raises when there are several cards and ``gpu`` is unknown: loading on whichever is current
    would ignore the choice.
    """
    try:
        import torch
    except ImportError:
        return None
    if not torch.cuda.is_available():
        return None
    if gpu is None:
        if torch.cuda.device_count() > 1:
            raise RuntimeError("NVML cannot tell this worker's GPUs apart; not loading")
        return None
    wanted = gpu.uuid.removeprefix("GPU-")
    for ordinal in range(torch.cuda.device_count()):
        if str(torch.cuda.get_device_properties(ordinal).uuid).removeprefix("GPU-") == wanted:
            torch.cuda.set_device(ordinal)
            # An engine in its own processes (vLLM) takes its card from the environment at start.
            if spec.exit_on_unload and torch.cuda.device_count() > 1:
                os.environ["CUDA_VISIBLE_DEVICES"] = str(ordinal)
            return ordinal
    raise RuntimeError(f"GPU {gpu.index} is not visible to CUDA in this worker")
