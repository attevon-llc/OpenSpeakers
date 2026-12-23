"""Removes the jobs a test client created, so a run on the live stack leaves no history behind."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

_DELETE_LIMIT = 100  # JobDeleteRequest.ids


def track_jobs(client: TestClient) -> list[str]:
    """A list that fills with the id of every job ``client`` creates from now on."""
    created: list[str] = []

    def record(response: httpx.Response) -> None:
        json = response.headers.get("content-type", "").startswith("application/json")
        if response.request.method != "POST" or not (response.is_success and json):
            return
        response.read()
        body = response.json() if response.content else None  # a 204 is labelled JSON too
        if isinstance(body, dict):
            created.extend(body.get("job_ids") or filter(None, [body.get("job_id")]))

    client.event_hooks = {"response": [record]}
    return created


def remove_jobs(client: TestClient, job_ids: list[str]) -> None:
    # The delete leaves unfinished jobs alone; cancelling a finished one only answers 409.
    for job_id in job_ids:
        client.delete(f"/api/tts/jobs/{job_id}")
    for start in range(0, len(job_ids), _DELETE_LIMIT):
        batch = job_ids[start : start + _DELETE_LIMIT]
        client.post("/api/tts/jobs/delete", json={"ids": batch}).raise_for_status()
