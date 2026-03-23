"""In-memory job queue for tracking prompt execution."""

from __future__ import annotations

import time
import uuid

from loguru import logger

_jobs: dict[str, dict] = {}


async def enqueue(prompt: str) -> str:
    """Create a new job with status 'queued'. Returns the job_id."""
    job_id = str(uuid.uuid4())
    _jobs[job_id] = {
        "id": job_id,
        "prompt": prompt,
        "status": "queued",
        "result": None,
        "created_at": time.time(),
        "started_at": None,
        "completed_at": None,
    }
    logger.info(f"Job enqueued: {job_id}")
    return job_id


async def update_status(
    job_id: str,
    status: str,
    result: str | None = None,
) -> None:
    """Update a job's status and optionally its result."""
    job = _jobs.get(job_id)
    if job is None:
        return
    job["status"] = status
    now = time.time()
    if status == "running":
        job["started_at"] = now
    elif status in ("done", "error"):
        job["result"] = result
        job["completed_at"] = now
    logger.info(f"Job {job_id} -> {status}")


async def get_job(job_id: str) -> dict | None:
    """Fetch a job by ID. Returns a dict or None if not found."""
    return _jobs.get(job_id)


async def prune_old_jobs(days: int = 7) -> None:
    """Delete jobs older than the specified number of days."""
    cutoff = time.time() - (days * 86400)
    old = [jid for jid, j in _jobs.items() if j["created_at"] < cutoff]
    for jid in old:
        del _jobs[jid]
    if old:
        logger.info(f"Pruned {len(old)} old jobs")
