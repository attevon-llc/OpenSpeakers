"""Check a request's ``extra`` against the model's settings in ``configs/models.yaml``."""

from __future__ import annotations


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _problem(param: dict, value: object) -> str | None:
    kind = param["type"]
    if kind == "range":
        if not (_is_number(value) and param["min"] <= value <= param["max"]):
            return f"must be a number from {param['min']} to {param['max']}"
    elif kind == "toggle":
        if not isinstance(value, bool):
            return "must be true or false"
    elif not isinstance(value, str) or len(value) > param.get("max_length", 128):
        return f"must be text of at most {param.get('max_length', 128)} characters"
    return None


def extra_error(params: list[dict], extra: dict) -> str | None:
    """Why ``extra`` is refused. Keys the model does not describe pass through."""
    for param in params:
        key = param["key"]
        if extra.get(key) is not None:
            problem = _problem(param, extra[key])
            if problem:
                return f"extra.{key} {problem}"
    return None
