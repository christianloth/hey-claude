"""Hey Claude -- main daemon entrypoint."""

from __future__ import annotations

import asyncio
import os
import signal
import sys
from pathlib import Path

import uvicorn
import yaml
from dotenv import load_dotenv
from loguru import logger


def main() -> None:
    # ---- 1. Load environment and config ------------------------------------
    project_root = Path(__file__).resolve().parent.parent
    load_dotenv(project_root / ".env")

    # If ANTHROPIC_API_KEY is empty, remove it so the Claude Agent SDK
    # falls back to OAuth (the signed-in Claude Code session)
    if not os.getenv("ANTHROPIC_API_KEY", "").strip():
        os.environ.pop("ANTHROPIC_API_KEY", None)

    config_path = project_root / "config" / "settings.yaml"
    with open(config_path) as f:
        settings = yaml.safe_load(f)

    # ---- 2. Configure loguru -----------------------------------------------
    log_dir = project_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    logger.remove()  # remove default stderr handler
    logger.add(
        log_dir / "agent.log",
        rotation="10 MB",
        retention="30 days",
        level=settings.get("log_level", "INFO"),
        format="{time:YYYY-MM-DD HH:mm:ss} | {level:<8} | {name}:{function}:{line} | {message}",
    )
    logger.add(sys.stderr, level=settings.get("log_level", "INFO"))

    logger.info("Hey Claude daemon starting...")

    # ---- 3. Prune old jobs -------------------------------------------------
    from agent import job_queue

    asyncio.run(job_queue.prune_old_jobs(settings.get("job_retention_days", 7)))

    # ---- 4. Initialize TTS ------------------------------------------------
    from agent.tts import TTSEngine

    tts = TTSEngine(engine=settings.get("tts_engine", "kokoro"))

    # ---- 5. Initialize STT ------------------------------------------------
    from agent.stt import WhisperSTT

    stt = WhisperSTT(model_name=settings.get("whisper_model", "base.en"))

    # ---- 6. Initialize Claude Runner ---------------------------------------
    from agent.runner import ClaudeRunner

    runner = ClaudeRunner(settings)

    from agent.summarizer import Summarizer

    summarizer = Summarizer(workspace=runner.workspace)

    # ---- 7. Start FastAPI in background ------------------------------------
    from agent.api_server import app, init_server

    init_server(runner, stt, summarizer)

    api_host = settings.get("api_host", "127.0.0.1")
    api_port = settings.get("api_port", 8080)

    uvi_config = uvicorn.Config(
        app,
        host=api_host,
        port=api_port,
        log_level="info",
    )
    uvi_server = uvicorn.Server(uvi_config)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    loop.create_task(uvi_server.serve())
    logger.info(f"FastAPI server starting on {api_host}:{api_port}")

    # ---- 8. Escape key cancel listener --------------------------------------
    from agent import cancel

    cancel.start_listener()

    # ---- 9. Wake word callback + listener ----------------------------------
    from agent import notify
    from agent.wake import WakeWordListener

    async def run_and_respond(prompt: str) -> None:
        if cancel.is_cancelled():
            cancel.set_active(False)
            return
        result = await runner.run(prompt)
        if not cancel.is_cancelled():
            short = await summarizer.shorten(result, max_seconds=5)
            tts.speak(short)
            await notify.send(short)
        cancel.set_current_task(None)
        cancel.set_active(False)

    def on_wake() -> None:
        cancel.reset()
        cancel.set_active(True)
        logger.info("Wake word detected")
        tts.speak("Listening")
        if cancel.is_cancelled():
            return
        text = stt.listen_and_transcribe()
        if cancel.is_cancelled():
            return
        if not text or len(text.strip()) < 3:
            tts.speak("I didn't catch that")
            return
        logger.info(f"Transcribed: {text!r}")
        tts.speak("On it")
        if cancel.is_cancelled():
            return
        task = asyncio.run_coroutine_threadsafe(run_and_respond(text), loop)
        cancel.set_current_task(task)

    wake_word_setting = settings.get("wake_word_model", "")
    # If it's a file path, resolve it relative to project root
    if wake_word_setting and ("/" in wake_word_setting or wake_word_setting.endswith(".onnx")):
        model_path = str(project_root / wake_word_setting)
    else:
        model_path = wake_word_setting  # pre-trained model name like "hey_jarvis"

    wake_listener: WakeWordListener | None = None
    try:
        wake_listener = WakeWordListener(
            model_path=model_path if model_path else None,
            callback=on_wake,
        )
        wake_listener.start()
    except Exception as e:
        logger.warning(f"Wake word listener failed to start: {e} -- voice activation disabled")

    # ---- 10. Startup announcement ------------------------------------------
    tts.speak("Hey Claude is ready")
    logger.info("Hey Claude is ready")

    # ---- 11. Signal handling + run forever ----------------------------------
    def shutdown(signum: int, frame: object) -> None:
        sig_name = signal.Signals(signum).name
        logger.info(f"Received {sig_name}, shutting down...")
        if wake_listener is not None:
            wake_listener.stop()
        uvi_server.should_exit = True
        loop.call_soon_threadsafe(loop.stop)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    try:
        loop.run_forever()
    finally:
        loop.close()
        logger.info("Hey Claude daemon stopped")


if __name__ == "__main__":
    main()
