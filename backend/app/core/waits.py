"""Waits for a worker's answer, bounded so they cannot starve the rest of the API.

A handler blocked in ``AsyncResult.get`` holds one of AnyIO's 40 worker threads
(https://anyio.readthedocs.io/en/stable/threads.html), which every sync route shares: with 40
waiting, even /health stalls. Only a few may wait at once; the rest are told to retry.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

import anyio
from fastapi import HTTPException

WAITS = anyio.CapacityLimiter(8)
_RETRY_AFTER_SECONDS = 5

_T = TypeVar("_T")


async def run_waiting(func: Callable[..., _T], *args: object) -> _T:
    """``func(*args)`` in a worker thread, or 503 at once when enough are already waiting."""
    try:
        WAITS.acquire_nowait()
    except anyio.WouldBlock:
        raise HTTPException(
            503,
            "Too many requests are waiting for a worker; try again shortly",
            headers={"Retry-After": str(_RETRY_AFTER_SECONDS)},
        ) from None
    try:
        return await anyio.to_thread.run_sync(func, *args)
    finally:
        WAITS.release()
