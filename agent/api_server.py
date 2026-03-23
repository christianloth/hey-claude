"""FastAPI HTTP server for iPhone Shortcut integration."""

from __future__ import annotations

import os
import secrets
import time

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from loguru import logger
from pydantic import BaseModel

from agent import cancel, job_queue, notify
from agent.runner import ClaudeRunner
from agent.stt import WhisperSTT
from agent.summarizer import Summarizer

# -- App & globals -----------------------------------------------------------

app = FastAPI(title="Hey Claude API", version="0.1.0")
security = HTTPBearer()

_start_time = time.time()
_runner: ClaudeRunner | None = None
_stt: WhisperSTT | None = None
_summarizer: Summarizer | None = None


def init_server(runner: ClaudeRunner, stt: WhisperSTT, summarizer: Summarizer | None = None) -> None:
    """Called by main.py to inject shared instances."""
    global _runner, _stt, _summarizer
    _runner = runner
    _stt = stt
    _summarizer = summarizer


# -- Auth --------------------------------------------------------------------


def _load_or_generate_token() -> str:
    """Load API_TOKEN from env, or generate and persist one."""
    token = os.getenv("API_TOKEN", "").strip()
    if token:
        return token

    token = secrets.token_urlsafe(32)
    logger.info(f"Generated API token: {token}  (saved to .env)")

    env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
    try:
        lines = []
        found = False
        if os.path.exists(env_path):
            with open(env_path) as f:
                for line in f:
                    if line.startswith("API_TOKEN="):
                        lines.append(f"API_TOKEN={token}\n")
                        found = True
                    else:
                        lines.append(line)
        if not found:
            lines.append(f"API_TOKEN={token}\n")
        with open(env_path, "w") as f:
            f.writelines(lines)
    except Exception as e:
        logger.warning(f"Could not write token to .env: {e}")

    os.environ["API_TOKEN"] = token
    return token


_api_token: str | None = None


def _get_token() -> str:
    global _api_token
    if _api_token is None:
        _api_token = _load_or_generate_token()
    return _api_token


async def verify_token(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> str:
    """FastAPI dependency that validates the Bearer token."""
    if credentials.credentials != _get_token():
        raise HTTPException(status_code=401, detail="Invalid or missing API token")
    return credentials.credentials


# -- Models ------------------------------------------------------------------


class PromptRequest(BaseModel):
    prompt: str
    notify: bool = False


# -- Background job runner ---------------------------------------------------


async def run_job(job_id: str, prompt: str, do_notify: bool) -> None:
    """Execute a Claude prompt in the background and update the job record."""
    if _runner is None:
        await job_queue.update_status(job_id, "error", result="Runner not initialized")
        return

    cancel.reset()
    cancel.set_active(True)
    await job_queue.update_status(job_id, "running")
    try:
        result = await _runner.run(prompt)
        await job_queue.update_status(job_id, "done", result=result)
        if do_notify and _summarizer:
            short = await _summarizer.shorten(result, max_seconds=5)
            await notify.send(short)
        elif do_notify:
            await notify.send(result[:200])
    except Exception as e:
        logger.exception(f"Job {job_id} failed: {e}")
        await job_queue.update_status(job_id, "error", result=str(e))
    finally:
        cancel.set_active(False)


# -- Routes ------------------------------------------------------------------


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "uptime_secs": round(time.time() - _start_time, 1),
    }


@app.post("/prompt")
async def submit_prompt(
    body: PromptRequest,
    background_tasks: BackgroundTasks,
    _token: str = Depends(verify_token),
) -> dict:
    job_id = await job_queue.enqueue(body.prompt)
    background_tasks.add_task(run_job, job_id, body.prompt, body.notify)
    return {"job_id": job_id, "status": "queued"}


@app.get("/job/{job_id}")
async def get_job(
    job_id: str,
    _token: str = Depends(verify_token),
) -> dict:
    job = await job_queue.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.post("/voice")
async def voice_input(
    request: Request,
    background_tasks: BackgroundTasks,
    _token: str = Depends(verify_token),
) -> dict:
    """Accept raw WAV audio, transcribe it, then enqueue as a prompt."""
    if _stt is None:
        raise HTTPException(status_code=503, detail="STT not initialized")

    audio_bytes = await request.body()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio body")

    text = _stt.transcribe(audio_bytes)
    if not text or len(text.strip()) < 3:
        raise HTTPException(status_code=400, detail="Could not transcribe audio")

    job_id = await job_queue.enqueue(text)
    background_tasks.add_task(run_job, job_id, text, True)
    return {"job_id": job_id, "status": "queued", "transcription": text}
