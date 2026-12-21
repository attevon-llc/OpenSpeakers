"""Libraries that generate on a thread of their own and wait forever when it raises."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from functools import wraps


class _Noted:
    """A block whose error is kept in ``errors`` instead of leaving it."""

    def __init__(self, errors: list[BaseException]) -> None:
        self.errors = errors

    def __enter__(self) -> None:
        pass

    def __exit__(self, _kind: object, error: BaseException | None, _trace: object) -> bool:
        if not isinstance(error, Exception | asyncio.CancelledError):
            return False
        self.errors.append(error)
        return True


def ending_on_error(
    source: Callable[..., AsyncIterator], errors: list[BaseException]
) -> Callable[..., AsyncIterator]:
    """``source`` as a stream that ends on an error, noted in ``errors`` for the caller to raise."""

    @wraps(source)
    async def stream(*args, **kwargs):
        with _Noted(errors):
            async for item in source(*args, **kwargs):
                yield item

    return stream
