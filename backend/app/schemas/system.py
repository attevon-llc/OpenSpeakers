"""Schemas of the system routes."""

from __future__ import annotations

from pydantic import BaseModel


class Limits(BaseModel):
    """The bounds a client needs before it sends a request."""

    max_upload_mb: int
