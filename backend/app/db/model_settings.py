"""Stored model settings. A null column means "use the default"."""

from __future__ import annotations

from dataclasses import dataclass, fields

from sqlalchemy.orm import Session

from app.db.models import ModelSetting


@dataclass(frozen=True)
class Override:
    gpu: int | None = None
    enabled: bool | None = None
    keep_loaded: bool | None = None
    idle_unload_seconds: int | None = None
    memory_cap_gb: float | None = None


def read_all(db: Session) -> dict[str, Override]:
    """Every row by model id: one query, at most one row per registered model."""
    names = [f.name for f in fields(Override)]
    return {
        row.model_id: Override(**{name: getattr(row, name) for name in names})
        for row in db.query(ModelSetting)
    }


def save(db: Session, model_id: str, values: dict) -> None:
    row = db.query(ModelSetting).filter(ModelSetting.model_id == model_id).one_or_none()
    if row is None:
        row = ModelSetting(model_id=model_id)
        db.add(row)
    for name, value in values.items():
        setattr(row, name, value)
    db.commit()
