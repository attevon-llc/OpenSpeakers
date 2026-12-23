"""The allowed cards as this container sees them, under their host indexes.

The host index is the one ``nvidia-smi`` shows and NVIDIA_VISIBLE_DEVICES takes, which follows
PCI bus order. A container numbers only its own cards, from 0, in that same order. Minor numbers
(/dev/nvidiaN) need not follow it, so they are never used.
https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/docker-specialized.html
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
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


def host_handles(pynvml) -> dict[int, object]:
    """NVML handles of the allowed cards by host index; NVML must be initialised.

    With more cards in sight than allowed, this sees the whole host. With as many, they are the
    allowed ones in PCI bus order. With fewer, nothing says which is which, so none is returned.
    """
    allowed = settings.allowed_gpu_list
    handles = [pynvml.nvmlDeviceGetHandleByIndex(i) for i in range(pynvml.nvmlDeviceGetCount())]
    if len(handles) > len(allowed):
        return {i: handle for i, handle in enumerate(handles) if i in allowed}
    if len(handles) < len(allowed):
        logger.warning("%d GPUs visible, %d allowed; using none", len(handles), len(allowed))
        return {}
    return dict(zip(allowed, handles, strict=True))


def visible_gpus(pynvml=None) -> list[GpuInfo]:
    """The allowed cards NVML shows here; empty without a driver. Never one that is not allowed."""
    if pynvml is None:
        try:
            import pynvml as installed
        except ImportError:
            return []
        pynvml = installed
    try:
        pynvml.nvmlInit()
        cards = []
        for index, handle in host_handles(pynvml).items():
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


def explicit_device(device: str) -> str:
    """``cuda`` with this thread's card number, for code that runs on a thread of its own.

    torch's current device is per thread, so ``cuda`` means card 0 in a new one.
    """
    if device != "cuda":
        return device
    import torch

    return f"cuda:{torch.cuda.current_device()}" if torch.cuda.is_available() else device


def on_this_gpu(target: Callable) -> Callable:
    """``target`` for another thread, bound to the card this thread is bound to."""
    try:
        import torch
    except ImportError:
        return target
    if not torch.cuda.is_available():
        return target
    ordinal = torch.cuda.current_device()

    def run(*args, **kwargs):
        torch.cuda.set_device(ordinal)
        return target(*args, **kwargs)

    return run
